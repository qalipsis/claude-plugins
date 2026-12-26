"""Behaviour of scripts/validate.sh that does not need a JVM or the network."""

import subprocess

from conftest import SCRIPTS


def run(*args):
    process = subprocess.run(["bash", str(SCRIPTS / "validate.sh"), *args], capture_output=True, text=True)
    return process.returncode, process.stdout, process.stderr


def test_help_explains_the_usage():
    code, out, _ = run("--help")
    assert code == 0
    assert "validate.sh" in out and ".yaml" in out


def test_requires_at_least_one_file():
    code, _, err = run()
    assert code == 2
    assert "No scenario given" in err


def test_reports_a_missing_file_without_starting_gradle():
    code, _, err = run("/nonexistent/MyScenario.kt")
    assert code == 2
    assert "File not found" in err


def test_rejects_unknown_options():
    code, _, err = run("--compile-everything")
    assert code == 2
    assert "Unknown option" in err


def test_help_documents_the_version_overrides():
    code, out, _ = run("--help")
    assert code == 0
    assert "QALIPSIS_VERSION=" in out
    assert "QALIPSIS_GRADLE_PLUGIN_VERSION=" in out


def test_every_pinned_version_is_passed_to_gradle():
    """The harness must compile against the pinned versions, not against Gradle's defaults."""
    script = (SCRIPTS / "validate.sh").read_text()
    for property_name in ("qalipsis.version", "qalipsis.gradle.plugin.version",
                          "kotest.version", "jackson.version"):
        assert f"-P{property_name}=" in script, f"{property_name} is not passed to Gradle"
    # The environment must win over gradle.properties, so each one has a ${VAR:-default}.
    for variable in ("QALIPSIS_VERSION", "QALIPSIS_GRADLE_PLUGIN_VERSION", "KOTEST_VERSION",
                     "JACKSON_VERSION"):
        assert f"${{{variable}:-" in script, f"{variable} cannot be overridden"


def test_rejects_an_unsupported_file_type(tmp_path):
    scenario = tmp_path / "scenario.txt"
    scenario.write_text("x")
    code, _, err = run(str(scenario))
    assert code == 2
    assert "Unsupported file" in err


def test_rejects_declarative_and_kotlin_scenarios_in_one_run(tmp_path):
    (tmp_path / "a.yaml").write_text("qalipsis: 1\n")
    (tmp_path / "B.kt").write_text("class B\n")
    code, _, err = run(str(tmp_path / "a.yaml"), str(tmp_path / "B.kt"))
    assert code == 2
    assert err


def test_stops_on_a_scenario_the_check_without_jvm_rejects(tmp_path):
    scenario = tmp_path / "broken.yaml"
    scenario.write_text("qalipsis: 1\nscenario:\n  name: broken\nload:\n  - unknownStep: {}\n")
    code, out, err = run(str(scenario))
    assert code == 1
    assert "broken.yaml:5" in out + err


def test_verifies_the_jms_scenarios_apart_from_the_others():
    """The javax and Jakarta broker clients share their class names: they never meet on one classpath."""
    script = (SCRIPTS / "validate.sh").read_text()
    assert "run_task jms" in script and "run_task jakarta" in script
