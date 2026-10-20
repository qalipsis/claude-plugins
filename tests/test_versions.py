"""Behaviour of tools/versions.py — the single source of truth for the pinned versions."""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))

import versions  # noqa: E402

PROPERTIES = """\
# Comment that must survive a rewrite.
qalipsis.version=0.18.f
qalipsis.gradle.plugin.version=0.1.6
kotest.version=5.9.1
jackson.version=2.17.2

org.gradle.caching=true
"""


def properties_file(tmp_path):
    path = tmp_path / "gradle.properties"
    path.write_text(PROPERTIES)
    return path


def test_reads_every_pinned_version(tmp_path):
    assert versions.read_properties(properties_file(tmp_path)) == {
        "qalipsis.version": "0.18.f",
        "qalipsis.gradle.plugin.version": "0.1.6",
        "kotest.version": "5.9.1",
        "jackson.version": "2.17.2",
        "org.gradle.caching": "true",
    }


def test_sets_a_version_in_place_and_keeps_the_rest(tmp_path):
    path = properties_file(tmp_path)
    versions.set_property(path, "qalipsis.version", "0.18.g")
    text = path.read_text()
    assert "qalipsis.version=0.18.g" in text
    assert "Comment that must survive a rewrite." in text
    assert "qalipsis.gradle.plugin.version=0.1.6" in text
    assert "org.gradle.caching=true" in text


def test_refuses_to_set_a_property_that_is_not_declared(tmp_path):
    path = properties_file(tmp_path)
    try:
        versions.set_property(path, "unknown.version", "1.0")
    except KeyError as error:
        assert "unknown.version" in str(error)
    else:
        raise AssertionError("setting an undeclared property must fail loudly")


def test_reads_the_bom_from_the_manifest_version_metadata(tmp_path):
    manifest = tmp_path / "plugin.json"
    manifest.write_text(json.dumps({"name": "p", "version": "1.2.3+bom0.18.f"}))
    assert versions.manifest_bom(manifest) == "0.18.f"


def test_reports_a_manifest_version_without_bom_metadata(tmp_path):
    manifest = tmp_path / "plugin.json"
    manifest.write_text(json.dumps({"name": "p", "version": "1.2.3"}))
    assert versions.manifest_bom(manifest) is None


def test_sets_the_bom_in_the_manifest_keeping_the_semver_part(tmp_path):
    manifest = tmp_path / "plugin.json"
    manifest.write_text(json.dumps({"name": "p", "version": "1.2.3+bom0.18.f"}, indent=2) + "\n")
    versions.set_manifest_bom(manifest, "0.19.a")
    assert json.loads(manifest.read_text())["version"] == "1.2.3+bom0.19.a"


def test_the_repository_declares_every_version_it_pins():
    declared = versions.read_properties(versions.VALIDATION_PROPERTIES)
    for key in ("qalipsis.version", "qalipsis.gradle.plugin.version", "kotest.version", "jackson.version"):
        assert key in declared, f"{key} must be a property, not hard-coded"


def test_the_build_file_takes_the_plugin_version_from_the_property():
    build = (versions.VALIDATION_PROJECT / "build.gradle.kts").read_text()
    settings = (versions.VALIDATION_PROJECT / "settings.gradle.kts").read_text()
    assert 'id("io.qalipsis.bootstrap")' in build
    assert "version" not in build.split('id("io.qalipsis.bootstrap")')[1].splitlines()[0]
    assert "qalipsis.gradle.plugin.version" in settings


def test_the_manifest_bom_matches_the_validation_project():
    assert versions.manifest_bom(versions.MANIFEST) == \
        versions.read_properties(versions.VALIDATION_PROPERTIES)["qalipsis.version"]
