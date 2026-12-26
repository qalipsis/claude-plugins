#!/usr/bin/env python3
"""Re-scores saved transcripts under the instruments as they are now, and reports what moves.

For each eval directory it computes the question-limit verdict under the unit used before 2026-10-20 (one question per list
item) and under the unit since (asks that need a decision), and the FR-11 check (events and meters targets asked), which did
not exist before. Nothing is regenerated: it costs nothing.

Usage: rescore.py RUN_DIR:EVAL_ID [RUN_DIR:EVAL_ID …]     (RUN_DIR may be a path; EVAL_ID the eval number)
"""

from __future__ import annotations

import pathlib
import sys

import check_transcript as ct

IGNORED = {".validation", ".simulated-user", "streams", ".claude"}
NOT_SCENARIOS = {"qalipsis.yml", "qalipsis.yaml", "application.yml", "application.yaml", "package.json",
                 # Files the eval harness writes next to the deliverables.
                 "drive.json", "tool_calls.json", "check_output.json", "check_transcript.json", "summary.json", "budget.json"}


def scenario_of(directory: pathlib.Path) -> str | None:
    for pattern in ("*.yaml", "*.yml", "*.json", "*.kt"):
        for path in sorted(directory.rglob(pattern)):
            if IGNORED & set(path.parts) or "fixtures" in path.parts or path.name in NOT_SCENARIOS:
                continue
            return path.read_text(encoding="utf-8", errors="replace")
    return None


def rescore(directory: pathlib.Path) -> dict:
    transcript = (directory / "transcript.txt").read_text(encoding="utf-8", errors="replace")
    turns = ct.assistant_turns(transcript)
    scenario = scenario_of(directory)
    old_max = max((ct.count_questions(turn) for turn in turns), default=0)
    new_max = max((ct.count_asks(turn) for turn in turns), default=0)
    observed = ct.observability_asked(transcript) if scenario is not None else None
    return {
        "old_max": old_max, "old_pass": old_max <= 4, "new_max": new_max, "new_pass": new_max <= 4,
        "fr11": None if observed is None else observed[0], "fr11_detail": None if observed is None else observed[1],
    }


def main(argv=None) -> None:
    for spec in argv or sys.argv[1:]:
        run, _, eval_id = spec.rpartition(":")
        directory = next(pathlib.Path(run).glob(f"eval-{eval_id}-*"))
        result = rescore(directory)
        moved = "MOVES " + ("pass->FAIL" if result["old_pass"] else "fail->PASS") if result["old_pass"] != result["new_pass"] else "same"
        print(f"eval {eval_id:>2} {directory.parent.name}: limit old {result['old_max']} new {result['new_max']} ({moved}); FR-11 {result['fr11']}")


if __name__ == "__main__":
    main()
