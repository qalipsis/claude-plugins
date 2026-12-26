"""Behaviour of the individual rules in tools/lint_plugin.py.

Each rule is tested against a throwaway repository tree, so a rule can be trusted to fail for
the reason it claims and to stay silent otherwise — a lint that cries wolf gets disabled.
"""

import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))

import lint_plugin  # noqa: E402

GOOD_PROPERTIES = """\
qalipsis.version=0.19.a
qalipsis.gradle.plugin.version=0.1.8
kotest.version=5.9.1
jackson.version=2.17.2
"""

GOOD_BUILD = """\
plugins {
    id("io.qalipsis.bootstrap")
}
dependencies {
    implementation("io.kotest:kotest-assertions-core-jvm:$kotestVersion")
}
"""

GOOD_SETTINGS = """\
pluginManagement {
    val v = extra.properties["qalipsis.gradle.plugin.version"] as String?
    plugins { id("io.qalipsis.bootstrap") version v!! }
}
"""

GOOD_SKILL = """\
---
name: qalipsis-scenario
description: Use when the user wants a QALIPSIS scenario.
---

# Workflow
"""

GOOD_REFERENCE = """\
---
plugin: kafka
namespace: kafka()
coordinate: io.qalipsis.plugin:qalipsis-plugin-kafka
gradle: apacheKafka()
steps: [consume, produce]
declarative: [kafka.consume, kafka.produce]
exports: [events, meters]
---

# Kafka

```yaml
events:
  export:
    kafka:
      enabled: true
```
"""


@pytest.fixture
def repo(tmp_path):
    """Builds a minimal, valid repository tree and returns its lint context."""
    plugin = tmp_path / "plugins" / "qalipsis-scenarios"
    skill = plugin / "skills" / "qalipsis-scenario"
    validation = skill / "templates" / "validation-project"
    for directory in (plugin / ".claude-plugin", tmp_path / ".claude-plugin",
                      skill / "references" / "plugins", skill / "scripts", validation):
        directory.mkdir(parents=True, exist_ok=True)

    (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps({
        "name": "qalipsis-scenarios", "version": "2.0.0+bom0.19.a", "description": "d",
    }, indent=2))
    (tmp_path / ".claude-plugin" / "marketplace.json").write_text(json.dumps({
        "name": "qalipsis", "owner": {"name": "AERIS"},
        "plugins": [{"name": "qalipsis-scenarios", "source": "./plugins/qalipsis-scenarios",
                     "version": "2.0.0+bom0.19.a"}],
    }, indent=2))
    (skill / "SKILL.md").write_text(GOOD_SKILL)
    (skill / "references" / "plugins" / "kafka.md").write_text(GOOD_REFERENCE)
    (skill / "scripts" / "har_to_steps.py").write_text("#!/usr/bin/env python3\nprint(1)\n")
    (skill / "templates" / "scenario.yaml.tmpl").write_text("x")
    (skill / "templates" / "Scenario.kt.tmpl").write_text("x")
    (skill / "templates" / "qalipsis.yml.tmpl").write_text("x")
    (skill / "references" / "scenario.schema.json").write_text(json.dumps({"$defs": {
        "rootStep": {"properties": {"kafka.consume": {}}},
        "nextStep": {"properties": {"kafka.produce": {}}},
    }}))
    (validation / "gradle.properties").write_text(GOOD_PROPERTIES)
    (validation / "build.gradle.kts").write_text(GOOD_BUILD)
    (validation / "settings.gradle.kts").write_text(GOOD_SETTINGS)
    return lint_plugin.LintContext(tmp_path)


def test_a_valid_tree_produces_no_problem(repo):
    assert lint_plugin.run_all(repo) == []


def test_every_rule_has_a_name_and_a_docstring():
    for rule in lint_plugin.RULES:
        assert rule.__doc__, f"{rule.__name__} has no docstring explaining the rule"
        assert rule.__name__.startswith("check_")


def test_manifest_rule_flags_a_missing_required_key(repo):
    path = repo.plugin_manifest
    manifest = json.loads(path.read_text())
    del manifest["description"]
    path.write_text(json.dumps(manifest))
    assert any("description" in problem for problem in lint_plugin.check_plugin_manifest(repo))


def test_manifest_rule_flags_unparseable_json(repo):
    repo.plugin_manifest.write_text("{not json")
    assert lint_plugin.check_plugin_manifest(repo)


def test_marketplace_rule_flags_a_version_mismatch(repo):
    marketplace = json.loads(repo.marketplace_manifest.read_text())
    marketplace["plugins"][0]["version"] = "9.9.9+bom0.18.f"
    repo.marketplace_manifest.write_text(json.dumps(marketplace))
    assert any("differs" in problem for problem in lint_plugin.check_marketplace_manifest(repo))


def test_marketplace_rule_flags_a_source_without_a_manifest(repo):
    marketplace = json.loads(repo.marketplace_manifest.read_text())
    marketplace["plugins"][0]["source"] = "./plugins/does-not-exist"
    repo.marketplace_manifest.write_text(json.dumps(marketplace))
    assert any("plugin.json" in problem for problem in lint_plugin.check_marketplace_manifest(repo))


def test_skill_rule_flags_missing_front_matter(repo):
    repo.skill_file.write_text("# Workflow without front matter\n")
    assert lint_plugin.check_skill_front_matter(repo)


def test_skill_rule_flags_a_skill_that_grew_too_long(repo):
    repo.skill_file.write_text(GOOD_SKILL + "\nfiller\n" * (lint_plugin.MAX_SKILL_LINES + 5))
    problems = lint_plugin.check_skill_size(repo)
    assert problems and str(lint_plugin.MAX_SKILL_LINES) in problems[0]


def test_reference_rule_flags_missing_front_matter_keys(repo):
    reference = repo.references / "kafka.md"
    reference.write_text(GOOD_REFERENCE.replace("coordinate: io.qalipsis.plugin:qalipsis-plugin-kafka\n", ""))
    assert any("coordinate" in problem for problem in lint_plugin.check_reference_front_matter(repo))


def test_exporter_rule_flags_an_undeclared_export_namespace(repo):
    reference = repo.references / "kafka.md"
    reference.write_text(GOOD_REFERENCE.replace("exports: [events, meters]", "exports: []"))
    problems = lint_plugin.check_exporter_declarations(repo)
    assert problems and "events" in problems[0]


def test_exporter_rule_is_silent_when_the_declaration_matches(repo):
    assert lint_plugin.check_exporter_declarations(repo) == []


def test_script_rule_flags_a_script_without_a_shebang(repo):
    (repo.scripts / "broken.py").write_text("print(1)\n")
    assert any("broken.py" in problem for problem in lint_plugin.check_script_shebangs(repo))


def test_template_rule_flags_a_missing_template(repo):
    (repo.templates / "Scenario.kt.tmpl").unlink()
    assert any("Scenario.kt.tmpl" in problem for problem in lint_plugin.check_templates(repo))


def test_version_rule_flags_a_missing_property(repo):
    repo.validation_properties.write_text(GOOD_PROPERTIES.replace("kotest.version=5.9.1\n", ""))
    assert any("kotest.version" in problem for problem in lint_plugin.check_pinned_versions(repo))


def test_version_rule_flags_a_bom_that_drifted_from_the_manifest(repo):
    repo.validation_properties.write_text(GOOD_PROPERTIES.replace("0.19.a", "0.19.b"))
    assert any("differs" in problem for problem in lint_plugin.check_pinned_versions(repo))


def test_version_rule_flags_a_manifest_without_bom_metadata(repo):
    manifest = json.loads(repo.plugin_manifest.read_text())
    manifest["version"] = "1.0.0"
    repo.plugin_manifest.write_text(json.dumps(manifest))
    assert any("build metadata" in problem for problem in lint_plugin.check_pinned_versions(repo))


def test_version_rule_flags_a_hard_coded_gradle_plugin_version(repo):
    repo.validation_build.write_text(GOOD_BUILD.replace(
        'id("io.qalipsis.bootstrap")', 'id("io.qalipsis.bootstrap") version "0.1.6"'))
    assert any("hard-codes" in problem for problem in lint_plugin.check_pinned_versions(repo))


def test_version_rule_flags_a_hard_coded_dependency_version(repo):
    repo.validation_build.write_text(GOOD_BUILD.replace("$kotestVersion", "5.9.1"))
    assert any("hard-codes" in problem for problem in lint_plugin.check_pinned_versions(repo))


def test_version_rule_flags_a_settings_file_that_ignores_the_property(repo):
    repo.validation_settings.write_text('pluginManagement { plugins { id("io.qalipsis.bootstrap") version "0.1.6" } }')
    assert any("settings.gradle.kts" in problem for problem in lint_plugin.check_pinned_versions(repo))


def test_main_returns_zero_on_a_valid_tree(repo, capsys):
    assert lint_plugin.main([str(repo.root)]) == 0
    assert "OK" in capsys.readouterr().out


def test_main_returns_one_and_names_the_failing_rule(repo, capsys):
    (repo.templates / "Scenario.kt.tmpl").unlink()
    assert lint_plugin.main([str(repo.root)]) == 1
    output = capsys.readouterr().out
    assert "check_templates" in output and "Scenario.kt.tmpl" in output


def test_detects_a_declarative_step_unknown_to_the_schema(repo):
    reference = repo.references / "kafka.md"
    reference.write_text(reference.read_text().replace("kafka.produce]", "kafka.publish]"))
    problems = lint_plugin.check_declarative_steps(repo)
    assert problems == ["kafka.md: declarative step 'kafka.publish' is not in the schema"]


def test_detects_a_missing_scenario_schema(repo):
    (repo.skill / "references" / "scenario.schema.json").unlink()
    assert any("scenario.schema.json" in problem for problem in lint_plugin.check_declarative_steps(repo))
