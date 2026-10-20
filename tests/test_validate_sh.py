"""Behaviour of scripts/validate.sh that does not need a JVM or the network."""

import subprocess

from conftest import SCRIPTS


def run(*args):
    process = subprocess.run(["bash", str(SCRIPTS / "validate.sh"), *args], capture_output=True, text=True)
    return process.returncode, process.stdout, process.stderr


def test_help_explains_the_usage():
    code, out, _ = run("--help")
    assert code == 0
    assert "validate.sh" in out and "MyScenario.kt" in out


def test_requires_at_least_one_file():
    code, _, err = run()
    assert code == 2
    assert "No Kotlin file given" in err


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
