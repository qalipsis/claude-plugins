#!/usr/bin/env python3
"""Measures trigger accuracy (AC-12): does the model load the skill for the queries that should, and only those?

Each query is sent alone, with only this plugin loaded (user settings and plugins are excluded so
the result does not depend on the machine), and counts as triggered when the model calls the
`Skill` tool for `qalipsis-scenario`. Triggering is stochastic, so every query is run `--runs`
times and the rate is computed over all runs.

Triggering depends on the model reading the skill list: run this with the model users run
(release numbers) and never tune the description on a cheaper one.

`--description` / `--description-file` evaluates a candidate frontmatter description without
touching the repository: the plugin is copied to a temporary directory and rewritten there.

Usage:
    run_triggers.py --model claude-opus-5 [--runs 3] [--description-file candidate.txt] [--out result.json]
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading

import budget as spending

REPO = pathlib.Path(__file__).resolve().parents[1]
PLUGIN_DIR = REPO / "plugins" / "qalipsis-scenarios"
SKILL_NAME = "qalipsis-scenario"
SKILL_FILE = pathlib.Path("skills") / SKILL_NAME / "SKILL.md"
QUERY_TIMEOUT_SECONDS = 300
POSITIVE_THRESHOLD = 0.90  # AC-12: triggers on at least 90 % of the positive queries
NEGATIVE_THRESHOLD = 0.10  # … and on at most 10 % of the negative ones


def triggered(events: list[dict]) -> bool:
    """True when the model invoked the skill through the Skill tool."""
    return any(
        block.get("type") == "tool_use"
        and block.get("name") == "Skill"
        and SKILL_NAME in str((block.get("input") or {}).get("skill", ""))
        for event in events if event.get("type") == "assistant"
        for block in event.get("message", {}).get("content", [])
    )


# Set by main(): every paid call goes through it.
BUDGET: spending.Budget | None = None


def run_query(query: str, model: str, plugin_dir: pathlib.Path, workdir: pathlib.Path,
              streams_dir: pathlib.Path | None = None) -> dict:
    """What the model did with `query` (see `observe`); the call is charged to the budget."""
    call = lambda: invoke(query, model, plugin_dir, workdir, streams_dir)  # noqa: E731
    return BUDGET.guarded(call, model) if BUDGET else call()[0]


TIMEOUT_COST_USD = 0.10  # a timed-out call reports no cost; charge a flat amount so the ledger is not understated
REPLY_EXCERPT_CHARS = 600


def parse_events(stdout: str) -> list[dict]:
    events = []
    for line in stdout.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def observe(events: list[dict]) -> dict:
    """The verdict and the evidence behind it: tools called in order and the start of the final reply.

    A miss is only understood by reading what the model did instead (asked a question? read files?
    answered directly?), so every trial keeps that, not just a boolean."""
    tools = [
        block["name"] + (f" {block['input']['skill']}" if block["name"] == "Skill" and "skill" in block.get("input", {}) else "")
        for event in events if event.get("type") == "assistant"
        for block in event.get("message", {}).get("content", [])
        if block.get("type") == "tool_use"
    ]
    result = next((event for event in events if event.get("type") == "result"), {})
    return {
        "triggered": triggered(events),
        "tools": tools,
        "reply": (result.get("result") or "")[:REPLY_EXCERPT_CHARS],
    }


def invoke(query: str, model: str, plugin_dir: pathlib.Path, workdir: pathlib.Path,
           streams_dir: pathlib.Path | None = None) -> tuple[dict, float]:
    """The observation and the cost of one query.

    The verdict is the `Skill` call, and it comes within the first turns; what the model does afterwards
    (reading files, writing a plan) is the dearest part of a call and changes nothing. So the process is
    stopped at that call (`STOP_ON_SKILL`), and the call is charged `KILLED_CALL_COST_USD`, an upper-bound
    estimate, because a stopped call reports no cost. A query that times out is judged on the output it produced."""
    command = ["claude", "--print", "--output-format", "stream-json", "--verbose", "--model", model,
               "--plugin-dir", str(plugin_dir), "--setting-sources", "project,local",
               "--permission-mode", "plan", "--max-budget-usd", str(MAX_CALL_USD), "--", query]
    stdout, status = stream(command, workdir)
    save_stream(stdout, query, streams_dir)
    events = parse_events(stdout)
    result = next((event for event in events if event.get("type") == "result"), None)
    if status == "timeout":
        return {**observe(events), "timed_out": True}, TIMEOUT_COST_USD
    if status == "skill":
        return {**observe(events), "stopped_at_skill": True}, estimate_stopped_cost(events, model)
    if result is not None and "budget" in str(result.get("subtype", "")) and result.get("total_cost_usd"):
        # stopped by the per-call cap: the verdict stands (a skill call would have come first), the cost is real
        return {**observe(events), "stopped_by_call_cap": True}, float(result["total_cost_usd"])
    if result is None or result.get("is_error"):
        raise RuntimeError(f"query failed: {(result or {}).get('result') or 'no result'}")
    return observe(events), float(result.get("total_cost_usd") or 0.0)


STOP_ON_SKILL = True
MAX_CALL_USD = 0.40  # hard cap per call, enforced by the CLI: a model that wanders cannot cost more
KILLED_CALL_COST_USD = 0.25  # fallback for a model whose price is not in PRICE_PER_INPUT_TOKEN_USD

# USD per input token, from the step-2 call of 2026-10-19: modelUsage reported 0.567088 USD for 18 input,
# 42,142 cache-write, 239,021 cache-read and 7,364 output tokens, which solves to 5 USD per million input tokens
# with output at 5x, cache writes at 1.25x and cache reads at 0.1x. Add a model only after such a measurement.
PRICE_PER_INPUT_TOKEN_USD = {"claude-opus-5": 5e-6}
ESTIMATE_MARGIN = 1.25  # the usage of a half-streamed message undercounts its output


def estimate_stopped_cost(events: list[dict], model: str) -> float:
    """The cost of a call stopped before it reported one, from the token usage of the messages seen so far."""
    price = PRICE_PER_INPUT_TOKEN_USD.get(model)
    if price is None:
        return KILLED_CALL_COST_USD
    usage_by_message = {
        event["message"].get("id"): event["message"].get("usage") or {}
        for event in events if event.get("type") == "assistant"
    }
    units = sum(
        usage.get("input_tokens", 0) + 1.25 * usage.get("cache_creation_input_tokens", 0)
        + 0.1 * usage.get("cache_read_input_tokens", 0) + 5 * usage.get("output_tokens", 0)
        for usage in usage_by_message.values()
    )
    return round(units * price * ESTIMATE_MARGIN, 4)


def stream(command: list[str], workdir: pathlib.Path) -> tuple[str, str]:
    """Runs the command and returns (stdout, "done" | "skill" | "timeout"); stops it at the Skill call."""
    process = subprocess.Popen(command, cwd=workdir, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    expired = threading.Event()

    def expire() -> None:
        expired.set()
        process.kill()

    timer = threading.Timer(QUERY_TIMEOUT_SECONDS, expire)
    timer.start()
    lines, status = [], "done"
    try:
        for line in process.stdout:
            lines.append(line)
            if STOP_ON_SKILL and triggered(parse_events(line)):
                status = "skill"
                process.kill()
                break
    finally:
        timer.cancel()
        process.wait()
    if status == "done" and expired.is_set():
        status = "timeout"
    return "".join(lines), status


def save_stream(stdout: str, query: str, streams_dir: pathlib.Path | None) -> None:
    if streams_dir is None:
        return
    streams_dir.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^a-z0-9]+", "-", query.lower())[:60].strip("-")
    existing = len(list(streams_dir.glob(f"{name}.*.jsonl")))
    (streams_dir / f"{name}.{existing + 1}.jsonl").write_text(stdout, encoding="utf-8")


def with_description(plugin_dir: pathlib.Path, description: str, into: pathlib.Path) -> pathlib.Path:
    """A copy of the plugin whose skill frontmatter carries `description`."""
    copy = into / "plugin"
    shutil.copytree(plugin_dir, copy, ignore=shutil.ignore_patterns(".validation-work"))
    skill = copy / SKILL_FILE
    text = skill.read_text(encoding="utf-8")
    rewritten, count = re.subn(
        r"^description:.*$", lambda _: "description: " + json.dumps(description), text, count=1, flags=re.MULTILINE,
    )
    if not count:
        raise ValueError("no description line in the SKILL.md frontmatter")
    skill.write_text(rewritten, encoding="utf-8")
    return copy


def summarize(results: list[dict]) -> dict:
    def rate(flag: bool) -> tuple[float, int]:
        rows = [row for row in results if row["should_trigger"] is flag]
        hits = sum(row["triggered"] for row in rows)
        return (hits / len(rows) if rows else 0.0), len(rows)

    positive, positive_runs = rate(True)
    negative, negative_runs = rate(False)
    return {
        "positive_trigger_rate": round(positive, 3), "positive_runs": positive_runs,
        "negative_trigger_rate": round(negative, 3), "negative_runs": negative_runs,
        "passes_ac12": positive >= POSITIVE_THRESHOLD and negative <= NEGATIVE_THRESHOLD,
    }


def main(argv=None) -> None:
    global BUDGET, STOP_ON_SKILL, KILLED_CALL_COST_USD, MAX_CALL_USD
    parser = argparse.ArgumentParser(description="Measure the skill's trigger accuracy (AC-12).")
    parser.add_argument("--model", required=True)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--queries", type=pathlib.Path, default=REPO / "evals" / "trigger-evals.json")
    parser.add_argument("--plugin-dir", type=pathlib.Path, default=PLUGIN_DIR)
    parser.add_argument("--description")
    parser.add_argument("--description-file", type=pathlib.Path)
    parser.add_argument("--out", type=pathlib.Path)
    parser.add_argument("--streams-dir", type=pathlib.Path, help="keep the raw stream-json of every call here")
    parser.add_argument("--max-call-usd", type=float, default=MAX_CALL_USD, help="hard cap per call")
    parser.add_argument("--run-to-end", action="store_true",
                        help="let every call finish instead of stopping it at the Skill call (dearer, same verdict)")
    parser.add_argument("--killed-call-cost", type=float, default=KILLED_CALL_COST_USD,
                        help="USD charged for a call stopped at the Skill call (it reports no cost)")
    parser.add_argument("--seed", type=pathlib.Path,
                        help="a directory copied into the working directory first, so 'my existing scenario' exists")
    parser.add_argument("--only", help="run only the queries containing this text (case-insensitive)")
    parser.add_argument("--call-estimate", type=float,
                        help="reserve this many USD per call instead of 1.5 x the dearest call seen")
    parser.add_argument("--positives-first", action="store_true",
                        help="run the should-trigger queries first, so a cap that bites loses negatives, not positives")
    parser.add_argument("--budget", type=float, default=spending.DEFAULT_CAP_USD, help="cumulative cap in USD")
    parser.add_argument("--budget-file", type=pathlib.Path, required=True, help="cumulative ledger, shared by runs")
    parser.add_argument("--batch-budget", type=float, help="cap in USD for this batch")
    parser.add_argument("--batch-file", type=pathlib.Path, help="ledger of this batch")
    args = parser.parse_args(argv)
    STOP_ON_SKILL = not args.run_to_end
    MAX_CALL_USD = args.max_call_usd
    KILLED_CALL_COST_USD = args.killed_call_cost
    BUDGET = spending.from_options(
        args.budget_file, args.budget, args.batch_file, args.batch_budget, args.call_estimate)

    queries = json.loads(args.queries.read_text())
    if args.only:
        queries = [case for case in queries if args.only.lower() in case["query"].lower()]
    description = args.description or (args.description_file.read_text().strip() if args.description_file else None)
    with tempfile.TemporaryDirectory(prefix="qalipsis-triggers-") as scratch:
        scratch_dir = pathlib.Path(scratch)
        plugin_dir = with_description(args.plugin_dir, description, scratch_dir) if description else args.plugin_dir
        workdir = scratch_dir / "work"
        if args.seed:
            shutil.copytree(args.seed, workdir)
        else:
            workdir.mkdir()
        jobs = [(case, run) for case in queries for run in range(args.runs)]
        # Round by round, so a cap that bites leaves complete rounds; positives first within a round.
        jobs.sort(key=lambda job: (job[1], not job[0]["should_trigger"] if args.positives_first else 0))
        partial_file = args.out.with_suffix(".partial.jsonl") if args.out else None
        def attempt(job):
            try:
                outcome = run_query(job[0]["query"], args.model, plugin_dir, workdir, args.streams_dir)
            except spending.BudgetExceeded:
                return None  # not measured: neither a hit nor a miss
            if partial_file:  # a crash later must not lose what was already paid for
                with open(partial_file, "a") as handle:
                    handle.write(json.dumps({"query": job[0]["query"], **outcome}) + "\n")
            return outcome

        with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
            outcomes = list(pool.map(attempt, jobs))
    results = [
        {"query": case["query"], "should_trigger": case["should_trigger"], **outcome}
        for (case, _), outcome in zip(jobs, outcomes) if outcome is not None
    ]
    skipped = sum(outcome is None for outcome in outcomes)
    report = {"model": args.model, "runs_per_query": args.runs, "description": description,
              "runs_skipped_by_budget": skipped, **summarize(results), "results": results}
    if skipped:
        report["passes_ac12"] = False  # an incomplete measurement is not a pass
        print(f"BUDGET: {skipped} of {len(jobs)} runs were not made; the rates below are partial.")
    if args.out:
        args.out.write_text(json.dumps(report, indent=2) + "\n")
    wrong = [r for r in results if r["triggered"] != r["should_trigger"]]
    print(json.dumps({k: v for k, v in report.items() if k not in ("results", "description")}, indent=2))
    for row in wrong:
        print(f"  {'MISSED' if row['should_trigger'] else 'FALSE TRIGGER'}: {row['query'][:110]}")
    sys.exit(0 if report["passes_ac12"] else 1)


if __name__ == "__main__":
    main()
