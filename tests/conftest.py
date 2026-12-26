import json
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "plugins" / "qalipsis-scenarios" / "skills" / "qalipsis-scenario" / "scripts"
SCHEMA = REPO / "plugins" / "qalipsis-scenarios" / "skills" / "qalipsis-scenario" / "references" / "scenario.schema.json"
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"


def run_script(name, *args, stdin=None):
    """Runs a skill script and returns (returncode, stdout, stderr)."""
    process = subprocess.run(
        [sys.executable, "-I", str(SCRIPTS / name), *[str(a) for a in args]],
        input=stdin,
        capture_output=True,
        text=True,
    )
    return process.returncode, process.stdout, process.stderr


def run_graph(name, *args, stdin=None):
    """Runs a parser and returns the journey it parsed, failing the test on a non-zero exit."""
    code, out, err = run_script(name, *args, "--format", "graph", stdin=stdin)
    assert code == 0, f"{name} failed ({code}): {err}"
    return json.loads(out)


def run_scenario(name, *args, stdin=None):
    """Runs a parser and returns the YAML scenario it prints, failing the test on a non-zero exit."""
    code, out, err = run_script(name, *args, stdin=stdin)
    assert code == 0, f"{name} failed ({code}): {err}"
    return out


@pytest.fixture
def validate(tmp_path):
    """Checks a printed YAML scenario with scripts/check_scenario.py, against the scenario schema."""

    def _validate(text):
        scenario = tmp_path / "scenario.yaml"
        scenario.write_text(text)
        code, out, err = run_script("check_scenario.py", scenario)
        assert code == 0, out + err

    return _validate
