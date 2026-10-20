#!/usr/bin/env python3
"""Extracts the DSL surface of the QALIPSIS plugins from their sources.

Used during an upgrade: run it against the old and the new release and diff the two reports to
see which namespaces, steps, defaults blocks and configuration namespaces moved. That diff is
what tells a maintainer which reference files actually need editing, instead of re-reading all
eighteen of them.

Usage:
    python3 tools/extract_dsl_facts.py --sources ~/src/qalipsis-plugins --out dsl-facts.json
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

NAMESPACE = re.compile(r"^fun (?:<[^>]+> )?(?:ScenarioSpecification|ConfigurableScenarioSpecification)\.(\w+)\(",
                       re.MULTILINE)
STEP = re.compile(r"^fun (?:<[^>]+> )?(\w+)(?:Namespace)?(?:Scenario|Plugin|Configurable\w*)?"
                  r"(?:Specification|ScenarioSpecification)?<?[^>]*>?\.(\w+)\(", re.MULTILINE)
DEFAULTS_MEMBER = re.compile(r"^\s{4}fun ([a-z]\w*)\(", re.MULTILINE)
CONFIG_NAMESPACE = re.compile(r'@ConfigurationProperties\(\s*"?([a-z][\w.\-]*)"?')
MONITORING_DEFAULT = re.compile(r"StepMonitoringConfiguration\(\)(\.all\(\))?")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Extract the QALIPSIS plugin DSL surface.")
    parser.add_argument("--sources", required=True, help="checkout of qalipsis-plugins (or a parent of it)")
    parser.add_argument("--out", help="write JSON here instead of stdout")
    args = parser.parse_args(argv)

    root = pathlib.Path(args.sources).expanduser()
    if not root.is_dir():
        print(f"Sources directory not found: {root}", file=sys.stderr)
        return 2

    facts: dict[str, dict] = {}
    for kotlin_file in root.rglob("src/main/kotlin/**/*.kt"):
        parts = kotlin_file.parts
        try:
            module = parts[parts.index("src") - 1]
        except ValueError:
            continue
        text = kotlin_file.read_text(encoding="utf-8", errors="replace")
        entry = facts.setdefault(module, {
            "namespaces": set(), "steps": set(), "defaults": set(),
            "configNamespaces": set(), "monitoringOnByDefault": None,
        })
        entry["namespaces"].update(NAMESPACE.findall(text))
        for receiver, function in STEP.findall(text):
            if function not in ("invoke",) and receiver.endswith(("Specification", "ScenarioSpecification")):
                entry["steps"].add(function)
        if "DefaultsExtension" in kotlin_file.name or "DefaultsStepSpecification" in kotlin_file.name:
            entry["defaults"].update(DEFAULTS_MEMBER.findall(text))
        entry["configNamespaces"].update(CONFIG_NAMESPACE.findall(text))
        for match in MONITORING_DEFAULT.finditer(text):
            if "StepSpecification" in kotlin_file.name:
                entry["monitoringOnByDefault"] = bool(match.group(1))

    serializable = {
        module: {
            key: (sorted(value) if isinstance(value, set) else value)
            for key, value in data.items()
        }
        for module, data in sorted(facts.items())
    }
    output = json.dumps(serializable, indent=2) + "\n"
    if args.out:
        pathlib.Path(args.out).write_text(output, encoding="utf-8")
        print(f"Wrote {args.out} ({len(serializable)} modules)")
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
