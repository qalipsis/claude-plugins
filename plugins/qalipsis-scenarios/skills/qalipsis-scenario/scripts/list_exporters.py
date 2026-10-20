#!/usr/bin/env python3
"""Lists the events/meters export targets and report publishers the references document.

The list lives in the reference files' front matter rather than in SKILL.md, so documenting a
new exporter makes it selectable without touching the skill's instructions.

Usage:
    python3 list_exporters.py            # human-readable, with the configuration namespaces
    python3 list_exporters.py --json     # machine-readable
    python3 list_exporters.py --references <dir>
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from _stepgraph import fail  # noqa: E402

DEFAULT_REFERENCES = pathlib.Path(__file__).resolve().parent.parent / "references" / "plugins"
LIST_PATTERN = re.compile(r"^(?P<key>plugin|exports|publishes):\s*(?P<value>.*)$")


def parse_front_matter(text: str) -> dict:
    """Reads the small subset of YAML the reference front matter uses: scalars and inline lists."""
    if not text.startswith("---"):
        return {}
    _, _, rest = text.partition("---")
    block, _, _ = rest.partition("\n---")
    data: dict = {}
    for line in block.splitlines():
        match = LIST_PATTERN.match(line.strip())
        if not match:
            continue
        key, raw = match.group("key"), match.group("value").strip()
        if raw.startswith("["):
            data[key] = [item.strip() for item in raw.strip("[]").split(",") if item.strip()]
        else:
            data[key] = raw
    return data


def discover(directory: pathlib.Path) -> dict:
    if not directory.is_dir():
        fail(f"References directory not found: {directory}")
    found: dict[str, list[str]] = {"events": [], "meters": [], "reports": []}
    for reference in sorted(directory.glob("*.md")):
        data = parse_front_matter(reference.read_text(encoding="utf-8", errors="replace"))
        name = data.get("plugin") or reference.stem
        for target in data.get("exports", []):
            if target in ("events", "meters"):
                found[target].append(name)
        if "report" in data.get("publishes", []):
            found["reports"].append(name)
    return found


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="List the documented export targets and report publishers.")
    parser.add_argument("--references", default=str(DEFAULT_REFERENCES), help="references/plugins directory")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = parser.parse_args(argv)

    found = discover(pathlib.Path(args.references))
    if args.json:
        json.dump(found, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return

    print("Events export targets:")
    for name in found["events"] or ["(none documented)"]:
        print(f"  {name:<16} events.export.{name}")
    print("\nMeters export targets:")
    for name in found["meters"] or ["(none documented)"]:
        print(f"  {name:<16} meters.export.{name}")
    print("\nReport publishers (besides the built-in console, html and junit):")
    for name in found["reports"] or ["(none documented)"]:
        print(f"  {name:<16} report.export.{name}")
    print("\nThe user may also name a target that is not listed; ask for its configuration namespace.")


if __name__ == "__main__":
    main()
