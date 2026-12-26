#!/usr/bin/env python3
"""Aggregates the per-eval check reports of one run into summary.json and a per-criterion table.

A check counts toward an acceptance criterion only for the evals where it applies (the checkers
omit conditional checks, e.g. the TCP question when the scenario has no TCP step), so the rate is
passed / applicable.

Usage: summarize_run.py RUN_DIR [--model M] [--evals evals.json]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re

# check name -> acceptance criterion (or a general quality gate)
CRITERION = {
    "apache-http-plugin": "AC-3",
    "explicit-warmup-strategy": "AC-3",
    "no-http-reuse-question": "AC-3",
    "tcp-reuse-question-asked": "AC-4",
    "tcp-reuse-question-per-step": "AC-4",
    "no-redundant-monitoring": "AC-5",
    "opt-outs-are-commented": "AC-5",
    "monitoring-question-asked-once": "AC-5",
    "connection-declared-once": "AC-6",
    "property-defaults-confirmed": "AC-7",
    "properties-match-yml": "AC-7",
    "no-hard-coded-endpoints": "AC-7",
    "no-export-without-target": "AC-8",
    "console-live-explicit": "AC-9",
    "report-publisher-configured": "AC-9",
    "kotest-assertions-only": "AC-10",
    "consent-before-web-search": "AC-11",
    "verified": "verified",
    "compiles": "verified",
    "scenario-generated": "verified",
    "stage-percentages-sum-to-100": "quality",
    "every-step-named": "quality",
    "step-names-unique": "quality",
    "defaults-imports-present": "quality",
    "secrets-are-placeholders": "quality",
    "at-most-four-questions-per-turn": "quality",  # the unit before 2026-10-20: one question per list item
    "at-most-four-asks-per-turn": "quality",
    "observability-question-asked": "FR-11",
}
AC_PREFIX = re.compile(r"^ac(\d+)-")  # per-eval expectations are named "acN-…" in evals.json
REPORTS = ("check_output.json", "check_transcript.json")


def load(path: pathlib.Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def skipped_checks(evals_file: pathlib.Path | None) -> dict[int, set[str]]:
    """Checks an eval declares as not applicable (`skip_checks`), e.g. the interview checks of a fix-in-place eval."""
    if evals_file is None:
        return {}
    return {case["id"]: set(case.get("skip_checks", [])) for case in json.loads(evals_file.read_text())["evals"]}


def summarize(run: pathlib.Path, model: str, evals_file: pathlib.Path | None = None) -> dict:
    skipped = skipped_checks(evals_file)
    evals, failed, errored = {}, {}, {}
    for directory in sorted(p for p in run.iterdir() if p.is_dir()):
        results = {}
        for report in REPORTS:
            for name, result in (load(directory / report).get("checks") or {}).items():
                results[name] = result["passed"]
        eval_id = int(directory.name.split("-")[1])
        results = {name: passed for name, passed in results.items() if name not in skipped.get(eval_id, set())}
        status = directory / "validate.status"
        results["verified"] = status.read_text().strip() == "0" if status.is_file() else False
        drive = load(directory / "drive.json")
        if drive.get("error") or not (drive or any((directory / report).is_file() for report in REPORTS)):
            errored[directory.name] = drive.get("error") or "the driver produced no result"
            continue
        evals[directory.name] = {
            "checks": results,
            "turns": drive.get("turns"),
            "permission_denials": drive.get("permission_denials", []),
            "cost_usd": drive.get("cost_usd"),
        }
        for name, passed in results.items():
            if not passed:
                failed.setdefault(name, []).append(directory.name)
    criteria: dict[str, dict] = {}
    for entry in evals.values():
        for name, passed in entry["checks"].items():
            prefix = AC_PREFIX.match(name)
            criterion = CRITERION.get(name) or (f"AC-{prefix.group(1)}" if prefix else "quality")
            bucket = criteria.setdefault(criterion, {"passed": 0, "applicable": 0})
            bucket["applicable"] += 1
            bucket["passed"] += bool(passed)
    return {
        "run": run.name, "model": model, "criteria": criteria, "failed_checks": failed,
        "not_scored": errored, "evals": evals,
    }


def render(summary: dict) -> str:
    lines = [f"model: {summary['model']}", "", "| criterion | passed | applicable | rate |", "|---|---|---|---|"]
    for name, bucket in sorted(summary["criteria"].items()):
        rate = 100 * bucket["passed"] / bucket["applicable"] if bucket["applicable"] else 0
        lines.append(f"| {name} | {bucket['passed']} | {bucket['applicable']} | {rate:.0f}% |")
    return "\n".join(lines)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=pathlib.Path)
    parser.add_argument("--model", default="unknown")
    parser.add_argument("--evals", type=pathlib.Path)
    args = parser.parse_args(argv)
    summary = summarize(args.run, args.model, args.evals)
    (args.run / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    clean = sum(all(e["checks"].values()) for e in summary["evals"].values())
    print(f"\n{clean}/{len(summary['evals'])} evals passed every check. Details: {args.run}/summary.json\n")
    print(render(summary))
    for name, failures in sorted(summary["failed_checks"].items(), key=lambda kv: -len(kv[1])):
        print(f"  {name}: {len(failures)} failure(s) — {', '.join(failures[:5])}")
    if summary["not_scored"]:
        print(f"\nNOT SCORED (the run itself failed, rerun them): {summary['not_scored']}")
    denials = {n: e["permission_denials"] for n, e in summary["evals"].items() if e["permission_denials"]}
    if denials:
        print(f"\nWARNING permission denials (the harness, not the skill, may be at fault): {denials}")


if __name__ == "__main__":
    main()
