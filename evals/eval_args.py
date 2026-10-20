#!/usr/bin/env python3
"""Prints the checker arguments an eval declares in evals.json, NUL-separated, for run_evals.sh.

Usage: eval_args.py evals.json ID output|transcript

`expect_scenario` / `forbid_scenario` become `--expect` / `--forbid` of check_output.py, and
`expect_transcript` becomes `--expect` of check_transcript.py. Each entry is {"name", "regex"}; a
name starting with "acN-" counts toward acceptance criterion AC-N in the run summary. `transcript_flags`
(e.g. `--per-step-tcp`) are passed to check_transcript.py as they are.
"""

import json
import pathlib
import sys

FLAGS = {
    "output": (("expect_scenario", "--expect"), ("forbid_scenario", "--forbid")),
    "transcript": (("expect_transcript", "--expect"),),
}


def arguments(case: dict, target: str) -> list[str]:
    arguments_ = [
        argument
        for key, flag in FLAGS[target]
        for entry in case.get(key, [])
        for argument in (flag, f"{entry['name']}={entry['regex']}")
    ]
    return arguments_ + (list(case.get("transcript_flags", [])) if target == "transcript" else [])


def main(argv=None) -> None:
    evals_file, eval_id, target = argv or sys.argv[1:4]
    cases = {case["id"]: case for case in json.loads(pathlib.Path(evals_file).read_text())["evals"]}
    sys.stdout.write("".join(argument + "\0" for argument in arguments(cases[int(eval_id)], target)))


if __name__ == "__main__":
    main()
