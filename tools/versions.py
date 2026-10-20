#!/usr/bin/env python3
"""Single source of truth for the versions this repository pins.

Four versions decide whether a generated scenario compiles: the QALIPSIS BOM, the QALIPSIS Gradle
plugin, Kotest (used inside `verify {}`, so it is a main-source dependency) and Jackson. They all
live as properties in the validation project's `gradle.properties`, so an upgrade is a property
edit — or a `-P` flag — instead of a code change.

The BOM additionally appears in the plugin manifest's version metadata (`1.0.0+bom0.18.f`), which
is what a user sees before installing. Keeping the two in step is this module's job, and
`tools/lint_plugin.py` fails the build when they drift.

Usage as a script:
    python3 tools/versions.py                 # show what is pinned
"""

from __future__ import annotations

import json
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = REPO / "plugins" / "qalipsis-scenarios" / ".claude-plugin" / "plugin.json"
MARKETPLACE = REPO / ".claude-plugin" / "marketplace.json"
VALIDATION_PROJECT = (
    REPO / "plugins" / "qalipsis-scenarios" / "skills" / "qalipsis-scenario" / "templates"
    / "validation-project"
)
VALIDATION_PROPERTIES = VALIDATION_PROJECT / "gradle.properties"

#: The versions an upgrade touches, in the order a report should show them.
PINNED = (
    ("qalipsis.version", "QALIPSIS BOM"),
    ("qalipsis.gradle.plugin.version", "QALIPSIS Gradle plugin"),
    ("kotest.version", "Kotest"),
    ("jackson.version", "Jackson"),
)

BOM_VERSION = re.compile(r"^(?P<semver>\d+\.\d+\.\d+)\+bom(?P<bom>.+)$")


def read_properties(path: pathlib.Path = VALIDATION_PROPERTIES) -> dict[str, str]:
    """Reads a Gradle properties file into a dict, ignoring comments and blank lines."""
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "!")):
            continue
        key, separator, value = stripped.partition("=")
        if separator:
            found[key.strip()] = value.strip()
    return found


def set_property(path: pathlib.Path, key: str, value: str) -> str:
    """Rewrites one property in place, keeping comments and order. Returns the previous value."""
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(rf"^(?P<prefix>{re.escape(key)}\s*=\s*)(?P<value>.*)$", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        raise KeyError(f"{path} declares no property '{key}'")
    previous = match.group("value").strip()
    path.write_text(pattern.sub(lambda m: m.group("prefix") + value, text, count=1), encoding="utf-8")
    return previous


def manifest_bom(path: pathlib.Path = MANIFEST) -> str | None:
    """The BOM carried by the manifest version's build metadata, or None when it carries none."""
    version = json.loads(path.read_text(encoding="utf-8")).get("version", "")
    match = BOM_VERSION.match(version)
    return match.group("bom") if match else None


def set_manifest_bom(path: pathlib.Path, bom: str) -> None:
    """Replaces the build metadata of the manifest version, keeping its semver part."""
    manifest = json.loads(path.read_text(encoding="utf-8"))
    semver = manifest.get("version", "0.0.0").split("+bom")[0]
    manifest["version"] = f"{semver}+bom{bom}"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def set_marketplace_version(path: pathlib.Path, plugin: str, version: str) -> None:
    """Keeps the marketplace entry's version identical to the plugin manifest's."""
    marketplace = json.loads(path.read_text(encoding="utf-8"))
    for entry in marketplace.get("plugins", []):
        if entry.get("name") == plugin:
            entry["version"] = version
    path.write_text(json.dumps(marketplace, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    properties = read_properties()
    print(f"Pinned in {VALIDATION_PROPERTIES.relative_to(REPO)}:")
    for key, label in PINNED:
        print(f"  {label:<24} {key:<32} {properties.get(key, '(missing)')}")
    bom = manifest_bom()
    print(f"\nManifest version metadata: +bom{bom}" if bom else "\nManifest carries no BOM metadata")
    print("Override for a single run, without editing anything:")
    print("  QALIPSIS_VERSION=0.18.g scripts/validate.sh MyScenario.kt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
