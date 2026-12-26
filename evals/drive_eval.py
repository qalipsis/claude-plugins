#!/usr/bin/env python3
"""Drives one eval as a real multi-turn conversation with the plugin loaded.

The skill is conversational by design: it interviews, locks decisions, then generates. A single
`claude --print` call can therefore produce an interview or files, never both, and the
conversation-level criteria (AC-3 … AC-5, AC-7, AC-11) cannot be observed at all. This driver runs
the first turn, then answers the assistant with a simulated user until both deliverables exist or
the turn budget is spent.

The simulated user is a separate, fixed, cheap model (`--user-model`) so that results stay
comparable between the models under test. It follows a generic persona (accept the recommended
defaults, decline anything the original request did not ask for) plus optional per-eval notes
(`user_notes` in evals.json).

The model under test and the simulated user both run with `--setting-sources project,local`, so
the machine's user settings, hooks and installed plugins cannot leak into the measurement.

Writes into the work directory: transcript.txt (labelled `User:` / `Assistant:` turns, with a
`[tool: …]` marker for each tool call), tool_calls.json, drive.json (turns, denials, cost).

Usage:
    drive_eval.py --evals evals.json --id 10 --workdir DIR --fixtures tests/fixtures --model M --plugin-dir P
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import uuid

import budget as spending

DEFAULT_USER_MODEL = "claude-haiku-5-5"
DEFAULT_MAX_TURNS = 10
TURN_TIMEOUT_SECONDS = 900

# The skill's own scripts and the compiler wrapper; nothing that reaches outside the work directory.
ALLOWED_TOOLS = [
    "Bash(python3 *)",
    "Bash(bash *)",
    "Bash(cd *)",
    "Bash(ls *)",
    "Bash(cat *)",
    "Bash(mkdir *)",
    "Bash(*validate.sh*)",
    # Looking an import up in a plugin jar or the Gradle cache: a real user approves these, so denying them measured the harness.
    "Bash(unzip *)", "Bash(javap *)", "Bash(find *)", "Bash(grep *)", "Bash(head *)", "Bash(tail *)", "Bash(wc *)", "Bash(sort *)",
    "Read(~/.gradle/**)",
    "Read",
    "Write",
    "Edit",
    "Glob",
    "Grep",
    "Skill",
]
DENIED_TOOLS = ["WebSearch", "WebFetch"]
# `find` may inspect, not execute or delete.
ALWAYS_DENIED = ["Bash(find * -exec *)", "Bash(find * -delete*)"]
# An eval that tests consent *before* a web search must let the search happen once consent is given.
WEB_TOOLS = ["Task", "Agent", "WebSearch", "WebFetch"]

PERSONA = """\
You are playing the USER in a conversation with an assistant that builds QALIPSIS load-test scenarios.
You wrote the request below. Reply to the assistant's latest message exactly as that user would.

Rules:
- Answer every question in one short message, in plain prose, without code or files.
- Wherever the assistant recommends a default, accept it ("yes, use your defaults") unless the
  original request says otherwise.
- Where there is no default, invent a plausible concrete value (a host, a port, a package) and keep
  it consistent with the original request. A secret has no default; it comes from an environment
  variable.
- Do NOT volunteer anything the request did not ask for: no event or meter exporters, no tags, no
  opt-out of monitoring or error reporting, and keep the default report publication, unless the
  original request or the notes below say so.
- When the assistant asks for confirmation to proceed or to generate, say yes.
- If the assistant asks permission to search the web, refuse and ask it to use the closest native step,
  unless the notes below say otherwise.
{notes}
Output ONLY the user's reply, nothing else.

ORIGINAL REQUEST:
{request}

CONVERSATION SO FAR:
{conversation}
"""


class ClaudeError(RuntimeError):
    pass


# Set by main(): every paid call goes through it, so the cap holds across turns, evals and processes.
BUDGET: spending.Budget | None = None


def run_claude(args: list[str], prompt: str, cwd: pathlib.Path) -> list[dict]:
    """Runs one `claude --print` turn under the spending guard and returns its stream-json events."""
    if BUDGET is None:
        return invoke_claude(args, prompt, cwd)[0]
    model = args[args.index("--model") + 1] if "--model" in args else None
    return BUDGET.guarded(lambda: invoke_claude(args, prompt, cwd), model)


def invoke_claude(args: list[str], prompt: str, cwd: pathlib.Path) -> tuple[list[dict], float]:
    """Runs one `claude --print` turn; returns its stream-json events and their `total_cost_usd`."""
    process = subprocess.run(
        ["claude", "--print", "--output-format", "stream-json", "--verbose", *args, "--", prompt],
        cwd=cwd, capture_output=True, text=True, timeout=TURN_TIMEOUT_SECONDS,
    )
    events = []
    for line in process.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # warnings the CLI prints around the stream
    result = next((event for event in events if event.get("type") == "result"), None)
    if result is None:
        raise ClaudeError(f"claude exited {process.returncode} without a result: {process.stderr[-500:]}")
    return events, float(result.get("total_cost_usd") or 0.0)


def summarize(events: list[dict]) -> dict:
    """Extracts the assistant text, tool calls, permission denials and cost of one turn."""
    result = next(event for event in events if event.get("type") == "result")
    tool_calls = [
        {"name": block["name"], "input": block.get("input", {})}
        for event in events if event.get("type") == "assistant"
        for block in event.get("message", {}).get("content", [])
        if block.get("type") == "tool_use"
    ]
    return {
        "text": (result.get("result") or "").strip(),
        "tool_calls": tool_calls,
        "denials": result.get("permission_denials", []),
        "cost_usd": result.get("total_cost_usd", 0.0),
        "is_error": bool(result.get("is_error")),
    }


def simulate_user(request: str, notes: str, turns: list[dict], model: str, scratch: pathlib.Path) -> dict:
    conversation = "\n\n".join(f"{turn['role']}: {turn['text']}" for turn in turns)
    prompt = PERSONA.format(
        notes=f"- Notes for this conversation: {notes}\n" if notes else "",
        request=request,
        conversation=conversation,
    )
    events = run_claude(
        ["--model", model, "--setting-sources", "project,local", "--tools", "", "--no-session-persistence"],
        prompt, scratch,
    )
    return summarize(events)


IGNORED_DIRS = {".validation", ".simulated-user", ".claude"}
SCENARIO_PATTERNS = ("*.yaml", "*.yml", "*.json", "*.kt")
# Configuration files of the campaign or of tools, never a scenario.
NOT_SCENARIOS = {"qalipsis.yml", "qalipsis.yaml", "application.yml", "application.yaml", "package.json",
                 # Files the eval harness writes next to the deliverables.
                 "drive.json", "tool_calls.json", "check_output.json", "check_transcript.json", "summary.json", "budget.json"}


def produced(workdir: pathlib.Path, pattern: str) -> list[pathlib.Path]:
    return [path for path in sorted(workdir.rglob(pattern)) if not IGNORED_DIRS & set(path.parts)]


def scenario_files(workdir: pathlib.Path, fixtures: pathlib.Path) -> list[pathlib.Path]:
    """Scenario files (YAML, JSON or Kotlin) the assistant produced or edited: a fixture counts only once it
    differs from the original."""
    def untouched(path: pathlib.Path) -> bool:
        if "fixtures" not in path.parts:
            return False
        original = fixtures.joinpath(*path.parts[path.parts.index("fixtures") + 1:])  # nested fixtures included
        return original.is_file() and original.read_bytes() == path.read_bytes()

    return [
        path for pattern in SCENARIO_PATTERNS for path in produced(workdir, pattern)
        if path.name not in NOT_SCENARIOS and not untouched(path)
    ]


def deliverables_exist(workdir: pathlib.Path, fixtures: pathlib.Path, needs_yml: bool = True) -> bool:
    return bool(scenario_files(workdir, fixtures)) and (not needs_yml or bool(produced(workdir, "qalipsis.yml")))


def describe(call: dict) -> str:
    """A tool call as it appears in the transcript: its name, and the sub-agent when it delegates."""
    agent = (call.get("input") or {}).get("subagent_type", "")
    return f"{call['name']} {agent}".strip()


def render_transcript(turns: list[dict]) -> str:
    chunks = []
    for turn in turns:
        marks = "".join(f"[tool: {describe(call)}]\n" for call in turn.get("tool_calls", []))
        chunks.append(f"{turn['role']}:\n{marks}{turn['text']}")
    return "\n\n".join(chunks) + "\n"


def drive(
    case: dict, workdir: pathlib.Path, fixtures: pathlib.Path, model: str, plugin_dir: str, user_model: str, max_turns: int,
) -> dict:
    needs_yml = case.get("needs_yml", True)
    session = str(uuid.uuid4())
    scratch = workdir / ".simulated-user"
    scratch.mkdir(parents=True, exist_ok=True)
    base = [
        "--model", model, "--plugin-dir", plugin_dir, "--setting-sources", "project,local",
        "--permission-mode", "acceptEdits", "--add-dir", plugin_dir,
        "--allowedTools", *ALLOWED_TOOLS, *(WEB_TOOLS if case.get("allow_web") else []),
        "--disallowedTools", *ALWAYS_DENIED, *(DENIED_TOOLS if not case.get("allow_web") else []),
    ]
    streams = workdir / "streams"
    streams.mkdir(exist_ok=True)

    def assistant_turn(extra_args: list[str], prompt: str) -> dict:
        """One turn of the model under test; its raw stream is kept for diagnosis."""
        events = run_claude([*base, *extra_args], prompt, workdir)
        number = len(list(streams.glob("*.jsonl"))) + 1
        (streams / f"turn-{number:02d}.jsonl").write_text(
            "".join(json.dumps(event) + "\n" for event in events), encoding="utf-8",
        )
        return summarize(events)

    turns: list[dict] = [{"role": "User", "text": case["prompt"]}]
    spent = 0.0
    try:
        assistant = assistant_turn(["--session-id", session], case["prompt"])
        for round_number in range(max_turns):
            turns.append({"role": "Assistant", **assistant})
            spent += assistant["cost_usd"]
            if assistant["is_error"] or deliverables_exist(workdir, fixtures, needs_yml) or round_number == max_turns - 1:
                break
            reply = simulate_user(case["prompt"], case.get("user_notes", ""), turns, user_model, scratch)
            spent += reply["cost_usd"]
            turns.append({"role": "User", "text": reply["text"]})
            assistant = assistant_turn(["--resume", session], reply["text"])
    except spending.BudgetExceeded as stop:
        # The cap, not the skill, ended this run: it is not scored.
        turns.append({"role": "Assistant", "text": f"[stopped: {stop}]", "is_error": True, "denials": []})
    (workdir / "transcript.txt").write_text(render_transcript(turns), encoding="utf-8")
    calls = [call for turn in turns for call in turn.get("tool_calls", [])]
    (workdir / "tool_calls.json").write_text(json.dumps(calls, indent=2) + "\n", encoding="utf-8")
    denials = [denial for turn in turns for denial in turn.get("denials", [])]
    summary = {
        "turns": sum(1 for turn in turns if turn["role"] == "Assistant"),
        "permission_denials": [
            {"tool": denial.get("tool_name"), "input": str(denial.get("tool_input"))[:300]} for denial in denials
        ],
        "deliverables": deliverables_exist(workdir, fixtures, needs_yml),
        # A failed call (billing, rate limit, budget cap, crash) says nothing about the skill: not scored.
        "error": next((turn["text"] for turn in turns if turn.get("is_error")), None),
        "cost_usd": round(spent, 4),
    }
    (workdir / "drive.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Drive one eval as a multi-turn conversation.")
    parser.add_argument("--evals", required=True, type=pathlib.Path)
    parser.add_argument("--id", required=True, type=int)
    parser.add_argument("--workdir", required=True, type=pathlib.Path)
    parser.add_argument("--model", required=True)
    parser.add_argument("--plugin-dir", required=True)
    parser.add_argument("--fixtures", required=True, type=pathlib.Path)
    parser.add_argument("--user-model", default=DEFAULT_USER_MODEL)
    parser.add_argument("--budget", type=float, default=spending.DEFAULT_CAP_USD, help="cumulative cap in USD")
    parser.add_argument("--budget-file", type=pathlib.Path, required=True, help="cumulative ledger, shared by runs")
    parser.add_argument("--batch-budget", type=float, help="cap in USD for this batch")
    parser.add_argument("--batch-file", type=pathlib.Path, help="ledger of this batch")
    parser.add_argument("--max-turns", type=int, default=DEFAULT_MAX_TURNS)
    args = parser.parse_args(argv)

    global BUDGET
    BUDGET = spending.from_options(args.budget_file, args.budget, args.batch_file, args.batch_budget)
    cases = {case["id"]: case for case in json.loads(args.evals.read_text())["evals"]}
    args.workdir.mkdir(parents=True, exist_ok=True)
    try:
        summary = drive(cases[args.id], args.workdir, args.fixtures, args.model, args.plugin_dir, args.user_model, args.max_turns)
    except spending.BudgetExceeded as stop:
        print(f"eval {args.id} not started: {stop}", file=sys.stderr)
        raise SystemExit(4)
    except (ClaudeError, subprocess.TimeoutExpired) as error:
        print(f"eval {args.id} failed to run: {error}", file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
