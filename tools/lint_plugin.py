#!/usr/bin/env python3
"""Lints the plugin repository: manifests, references, scripts, templates and pinned versions.

Each rule below guards a mistake that is invisible until a user hits it — a malformed manifest
that stops the plugin loading, a reference that documents an exporter without declaring it (so
the skill never offers it), a SKILL.md that has grown past the point where its rules are followed,
or a version pinned in two places that have drifted apart.

Rules are plain functions taking a [LintContext] and returning a list of problems, so each one can
be read, tested and reasoned about on its own. Add a rule by writing the function and appending it
to [RULES].

Usage:
    python3 tools/lint_plugin.py [path/to/repository]
"""

from __future__ import annotations

import json
import pathlib
import re
import sys
from typing import Callable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import versions  # noqa: E402

#: Beyond this, instruction-following degrades: the mandatory rules start being skipped.
MAX_SKILL_LINES = 300

#: Front-matter keys every plugin reference must carry, because the skill and the tooling read them.
REQUIRED_REFERENCE_KEYS = ("plugin:", "coordinate:", "gradle:", "declarative:")

#: Required top-level keys of each manifest.
REQUIRED_PLUGIN_KEYS = ("name", "version", "description")
REQUIRED_MARKETPLACE_KEYS = ("name", "owner", "plugins")


class LintContext:
    """The paths a rule needs, resolved once from the repository root.

    Keeping them here rather than in module constants is what lets the rules run against a
    throwaway tree in the tests instead of only against this checkout.
    """

    def __init__(self, root: pathlib.Path):
        self.root = pathlib.Path(root)
        self.plugin = self.root / "plugins" / "qalipsis-scenarios"
        self.skill = self.plugin / "skills" / "qalipsis-scenario"
        self.plugin_manifest = self.plugin / ".claude-plugin" / "plugin.json"
        self.marketplace_manifest = self.root / ".claude-plugin" / "marketplace.json"
        self.skill_file = self.skill / "SKILL.md"
        self.references = self.skill / "references" / "plugins"
        self.scripts = self.skill / "scripts"
        self.templates = self.skill / "templates"
        self.validation_project = self.templates / "validation-project"
        self.validation_properties = self.validation_project / "gradle.properties"
        self.validation_build = self.validation_project / "build.gradle.kts"
        self.validation_settings = self.validation_project / "settings.gradle.kts"

    def relative(self, path: pathlib.Path) -> str:
        try:
            return str(path.relative_to(self.root))
        except ValueError:
            return str(path)

    def read_json(self, path: pathlib.Path) -> tuple[dict, list[str]]:
        """Reads a JSON file, returning ({}, [problem]) instead of raising, so one bad file
        does not hide the problems in all the others."""
        try:
            return json.loads(path.read_text(encoding="utf-8")), []
        except FileNotFoundError:
            return {}, [f"{self.relative(path)}: file is missing"]
        except json.JSONDecodeError as error:
            return {}, [f"{self.relative(path)}: invalid JSON — {error}"]

    def read_text(self, path: pathlib.Path) -> tuple[str, list[str]]:
        try:
            return path.read_text(encoding="utf-8"), []
        except FileNotFoundError:
            return "", [f"{self.relative(path)}: file is missing"]


def front_matter(text: str) -> str:
    """The raw YAML front matter of a Markdown file, or an empty string when it has none."""
    if not text.startswith("---"):
        return ""
    return text.split("---", 2)[1] if text.count("---") >= 2 else ""


def check_plugin_manifest(context: LintContext) -> list[str]:
    """The plugin manifest must parse and declare name, version and description.

    Claude Code refuses to load a plugin whose manifest is malformed, and the failure surfaces to
    the user as a missing plugin rather than as a parse error, so it is worth catching here.
    """
    manifest, problems = context.read_json(context.plugin_manifest)
    for key in REQUIRED_PLUGIN_KEYS:
        if key not in manifest:
            problems.append(f"{context.relative(context.plugin_manifest)}: missing key '{key}'")
    return problems


def check_marketplace_manifest(context: LintContext) -> list[str]:
    """The marketplace must parse, point at real plugins, and agree with them on the version.

    A marketplace entry whose version differs from the plugin's own tells users they installed
    something they did not: the entry is what the install command reads.
    """
    marketplace, problems = context.read_json(context.marketplace_manifest)
    for key in REQUIRED_MARKETPLACE_KEYS:
        if key not in marketplace:
            problems.append(f"{context.relative(context.marketplace_manifest)}: missing key '{key}'")

    manifest, _ = context.read_json(context.plugin_manifest)
    for entry in marketplace.get("plugins", []):
        source = context.root / entry.get("source", "")
        if not (source / ".claude-plugin" / "plugin.json").is_file():
            problems.append(
                f"{context.relative(context.marketplace_manifest)}: plugin source "
                f"{entry.get('source')} has no .claude-plugin/plugin.json"
            )
        if entry.get("name") == manifest.get("name") and entry.get("version") != manifest.get("version"):
            problems.append(
                f"{context.relative(context.marketplace_manifest)}: version {entry.get('version')} "
                f"differs from plugin.json version {manifest.get('version')}"
            )
    return problems


def check_skill_front_matter(context: LintContext) -> list[str]:
    """SKILL.md must carry front matter with a name and a description.

    The description is the only thing Claude sees when deciding whether to use the skill, so a
    missing one makes the whole plugin inert.
    """
    text, problems = context.read_text(context.skill_file)
    if not text:
        return problems
    head = front_matter(text)
    if not head:
        return problems + [f"{context.relative(context.skill_file)}: missing YAML front matter"]
    for key in ("name:", "description:"):
        if key not in head:
            problems.append(f"{context.relative(context.skill_file)}: front matter has no '{key}'")
    return problems


def check_skill_size(context: LintContext) -> list[str]:
    """SKILL.md must stay under [MAX_SKILL_LINES] lines.

    The mandatory rules compete for attention with everything else in the file; past a few hundred
    lines they start being skipped, which shows up as generated scenarios that quietly break a
    convention rather than as an error.
    """
    text, problems = context.read_text(context.skill_file)
    lines = len(text.splitlines())
    if lines > MAX_SKILL_LINES:
        problems.append(
            f"{context.relative(context.skill_file)}: {lines} lines, the limit is {MAX_SKILL_LINES} "
            "— move detail into references/"
        )
    return problems


def check_reference_front_matter(context: LintContext) -> list[str]:
    """Every plugin reference must declare plugin, coordinate and gradle in its front matter.

    The skill reads those to name the dependency and the Gradle accessor a scenario needs; without
    them it has to guess, and a wrong Maven coordinate is a build failure for the user.
    """
    problems: list[str] = []
    for reference in sorted(context.references.glob("*.md")):
        text = reference.read_text(encoding="utf-8", errors="replace")
        head = front_matter(text)
        if not head:
            problems.append(f"{reference.name}: missing front matter")
            continue
        for key in REQUIRED_REFERENCE_KEYS:
            if key not in head:
                problems.append(f"{reference.name}: front matter has no '{key}'")
    return problems


def check_exporter_declarations(context: LintContext) -> list[str]:
    """A reference documenting `events.export.*` or `meters.export.*` must declare it in `exports:`.

    `scripts/list_exporters.py` builds the list of export targets from that front matter, so an
    undeclared exporter is documented but never offered to the user — the failure mode AC-8 of the
    specification exists to prevent.
    """
    problems: list[str] = []
    for reference in sorted(context.references.glob("*.md")):
        text = reference.read_text(encoding="utf-8", errors="replace")
        head = front_matter(text)
        declared_match = re.search(r"^exports:\s*\[(.*)\]", head, re.MULTILINE)
        declared = {
            item.strip() for item in (declared_match.group(1).split(",") if declared_match else [])
            if item.strip()
        }
        for family in ("events", "meters"):
            documents = re.search(rf"^\s*{family}\.export\.[a-z0-9\-]+", text, re.MULTILINE) or \
                re.search(rf"^{family}:\s*$", text, re.MULTILINE)
            if documents and family not in declared:
                problems.append(
                    f"{reference.name}: documents {family}.export but does not declare "
                    f"'exports: [{family}]' in its front matter, so list_exporters.py will not "
                    "offer it"
                )
    return problems


def check_declarative_steps(context: LintContext) -> list[str]:
    """The step types a plugin reference declares must exist in the JSON Schema of the scenarios.

    The schema is generated from the pinned QALIPSIS version; a reference naming a type it does not
    know teaches the model a step that fails the validation of every scenario using it.
    """
    schema_file = context.skill / "references" / "scenario.schema.json"
    schema, problems = context.read_json(schema_file)
    if not schema:
        return problems or [f"{context.relative(schema_file)} is missing"]
    definitions = schema.get("$defs", {})
    known = set(definitions.get("rootStep", {}).get("properties", {})) \
        | set(definitions.get("nextStep", {}).get("properties", {}))
    for reference in sorted(context.references.glob("*.md")):
        match = re.search(r"^declarative:\s*\[(.*)\]\s*$", front_matter(
            reference.read_text(encoding="utf-8", errors="replace")) or "", re.MULTILINE)
        for step_type in (t.strip() for t in (match.group(1).split(",") if match else []) if t.strip()):
            if step_type not in known:
                problems.append(f"{reference.name}: declarative step '{step_type}' is not in the schema")
    return problems


def check_script_shebangs(context: LintContext) -> list[str]:
    """Skill scripts must start with a shebang or a module docstring.

    They are run directly as well as through `python3`, and a script that starts with code is also
    a script nobody can read the purpose of.
    """
    problems: list[str] = []
    for script in sorted(context.scripts.glob("*.py")):
        if not script.read_text(encoding="utf-8", errors="replace").startswith(
            ("#!/usr/bin/env python3", '"""')
        ):
            problems.append(f"{script.name}: missing shebang or module docstring")
    return problems


def check_templates(context: LintContext) -> list[str]:
    """The scenario and qalipsis.yml templates must exist.

    SKILL.md points at them by name; a missing template leaves the model inventing a structure
    that the conventions were written to standardise.
    """
    problems: list[str] = []
    for name in ("scenario.yaml.tmpl", "Scenario.kt.tmpl", "qalipsis.yml.tmpl"):
        if not (context.templates / name).is_file():
            problems.append(f"templates/{name} is missing")
    return problems


def check_pinned_versions(context: LintContext) -> list[str]:
    """Every version a compilation depends on must be a property, and the copies must agree.

    The BOM appears both in the validation project and in the manifest version metadata, which is
    what a user reads before installing; drift between them is a compatibility claim that is not
    true. A version hard-coded in a build file breaks the promise that an upgrade is one edit.
    """
    problems: list[str] = []
    manifest, manifest_problems = context.read_json(context.plugin_manifest)
    problems += manifest_problems

    bom = versions.manifest_bom(context.plugin_manifest) if manifest else None
    if manifest and not bom:
        problems.append(
            f"{context.relative(context.plugin_manifest)}: version "
            f"'{manifest.get('version', '')}' must carry the BOM as build metadata, "
            "e.g. 2.0.0+bom0.19.a"
        )

    properties_text, properties_problems = context.read_text(context.validation_properties)
    problems += properties_problems
    if properties_text:
        pinned = versions.read_properties(context.validation_properties)
        for key, label in versions.PINNED:
            if key not in pinned:
                problems.append(
                    f"{context.relative(context.validation_properties)}: {label} ({key}) is not "
                    "pinned as a property"
                )
        if bom and pinned.get("qalipsis.version") and pinned["qalipsis.version"] != bom:
            problems.append(
                f"plugin.json version metadata (+bom{bom}) differs from the validation project's "
                f"qalipsis.version ({pinned['qalipsis.version']})"
            )

    build_text, build_problems = context.read_text(context.validation_build)
    problems += build_problems
    if re.search(r'id\("io\.qalipsis\.bootstrap"\)\s+version', build_text):
        problems.append(
            f"{context.relative(context.validation_build)} hard-codes the Gradle plugin version; "
            "it must come from qalipsis.gradle.plugin.version, resolved in settings.gradle.kts"
        )
    for library in ("io.kotest:kotest-assertions-core-jvm", "io.kotest:kotest-assertions-json-jvm",
                    "com.fasterxml.jackson.module:jackson-module-kotlin"):
        if re.search(rf'"{re.escape(library)}:\d', build_text):
            problems.append(
                f"{context.relative(context.validation_build)} hard-codes a version for {library}; "
                "read it from the matching property instead"
            )

    settings_text, settings_problems = context.read_text(context.validation_settings)
    problems += settings_problems
    if settings_text and "qalipsis.gradle.plugin.version" not in settings_text:
        problems.append(
            f"{context.relative(context.validation_settings)} must resolve the Gradle plugin "
            "version from the qalipsis.gradle.plugin.version property"
        )
    return problems


#: Every rule, in the order the report shows them. Append a new rule here once it has a test.
RULES: tuple[Callable[[LintContext], list[str]], ...] = (
    check_plugin_manifest,
    check_marketplace_manifest,
    check_skill_front_matter,
    check_skill_size,
    check_reference_front_matter,
    check_exporter_declarations,
    check_declarative_steps,
    check_script_shebangs,
    check_templates,
    check_pinned_versions,
)


def run_all(context: LintContext) -> list[tuple[str, list[str]]]:
    """Runs every rule and returns the failing ones as (rule name, problems).

    A rule that passes is left out, so an empty result means a clean repository.
    """
    results = []
    for rule in RULES:
        problems = rule(context)
        if problems:
            results.append((rule.__name__, problems))
    return results


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    root = pathlib.Path(argv[0]) if argv else versions.REPO
    context = LintContext(root)

    failures = run_all(context)
    if not failures:
        print(f"Plugin lint: OK ({len(RULES)} rules, {context.relative(context.root) or '.'})")
        return 0

    print("Plugin lint found problems:")
    for rule_name, problems in failures:
        print(f"\n  {rule_name}")
        for problem in problems:
            print(f"    - {problem}")
    print(f"\n{sum(len(p) for _, p in failures)} problem(s) in {len(failures)} of {len(RULES)} rules.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
