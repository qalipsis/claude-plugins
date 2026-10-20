import json
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "plugins" / "qalipsis-scenarios" / "skills" / "qalipsis-scenario" / "scripts"
SCHEMA = REPO / "plugins" / "qalipsis-scenarios" / "skills" / "qalipsis-scenario" / "references" / "step-graph.schema.json"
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
    """Runs a parser and returns its step graph, failing the test on a non-zero exit."""
    code, out, err = run_script(name, *args, stdin=stdin)
    assert code == 0, f"{name} failed ({code}): {err}"
    return json.loads(out)


@pytest.fixture(scope="session")
def schema():
    return json.loads(SCHEMA.read_text())


@pytest.fixture(scope="session")
def validate(schema):
    from jsonschema import Draft202012Validator

    validator = Draft202012Validator(schema)

    def _validate(graph):
        errors = sorted(validator.iter_errors(graph), key=lambda e: e.path)
        assert not errors, "\n".join(f"{list(e.path)}: {e.message}" for e in errors)

    return _validate
