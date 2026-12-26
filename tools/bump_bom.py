#!/usr/bin/env python3
"""Bumps the versions this repository pins, keeping every copy of them in step.

An upgrade touches more than one file by design: the validation project's properties decide what
the scenarios compile against, and the plugin manifest's version metadata is what a user sees
before installing. This tool owns that fan-out so it cannot rot; `tools/lint_plugin.py` fails the
build if it ever does. After a bump of the BOM, regenerate the JSON Schema of the scenarios with
`tools/refresh_schema.sh`: the steps and options it lists are those of the pinned version.

Usage:
    python3 tools/bump_bom.py 0.19.b                        # the QALIPSIS BOM
    python3 tools/bump_bom.py --gradle-plugin 0.1.9         # the QALIPSIS Gradle plugin
    python3 tools/bump_bom.py 0.19.b --gradle-plugin 0.1.9 --kotest 5.9.1 --jackson 2.17.2
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import versions  # noqa: E402

REPO = versions.REPO


def bump_bom(new: str) -> list[str]:
    """Bumps the BOM everywhere: the properties, the manifest metadata, the marketplace, the prose."""
    touched = []
    old = versions.set_property(versions.VALIDATION_PROPERTIES, "qalipsis.version", new)
    touched.append(str(versions.VALIDATION_PROPERTIES.relative_to(REPO)))

    versions.set_manifest_bom(versions.MANIFEST, new)
    manifest_version = json.loads(versions.MANIFEST.read_text(encoding="utf-8"))["version"]
    touched.append(str(versions.MANIFEST.relative_to(REPO)))

    versions.set_marketplace_version(versions.MARKETPLACE, "qalipsis-scenarios", manifest_version)
    touched.append(str(versions.MARKETPLACE.relative_to(REPO)))

    if old and old != new:
        skill = versions.REPO / "plugins" / "qalipsis-scenarios" / "skills" / "qalipsis-scenario"
        prose = [skill / "SKILL.md", *sorted(skill.glob("references/*.md")),
                 REPO / "COMPATIBILITY.md", REPO / "README.md", REPO / "docs" / "implementation.md"]
        for path in prose:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            if old in text:
                path.write_text(text.replace(old, new), encoding="utf-8")
                touched.append(str(path.relative_to(REPO)))
    return touched


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Bump the pinned versions.")
    parser.add_argument("bom", nargs="?", help="new QALIPSIS BOM version, e.g. 0.19.b")
    parser.add_argument("--gradle-plugin", help="new io.qalipsis.bootstrap version")
    parser.add_argument("--kotest", help="new Kotest version")
    parser.add_argument("--jackson", help="new Jackson version")
    args = parser.parse_args(argv)

    if not any((args.bom, args.gradle_plugin, args.kotest, args.jackson)):
        parser.error("nothing to bump: pass a BOM version and/or one of the --* options")

    touched: list[str] = []
    if args.bom:
        touched += bump_bom(args.bom)
    for value, key in ((args.gradle_plugin, "qalipsis.gradle.plugin.version"),
                       (args.kotest, "kotest.version"), (args.jackson, "jackson.version")):
        if value:
            versions.set_property(versions.VALIDATION_PROPERTIES, key, value)
            touched.append(f"{versions.VALIDATION_PROPERTIES.relative_to(REPO)} ({key})")

    for path in dict.fromkeys(touched):
        print(f"  updated {path}")
    print()
    for key, label in versions.PINNED:
        print(f"  {label:<24} {versions.read_properties()[key]}")
    print("\nNext: review references/plugins/*.md against the new release, run the unit tests, "
          "compile the examples and run the eval suite before publishing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
