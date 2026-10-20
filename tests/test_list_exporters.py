"""Behaviour of scripts/list_exporters.py — export-target discovery from the references."""

import json

from conftest import run_script


def exporters(*args):
    code, out, err = run_script("list_exporters.py", "--json", *args)
    assert code == 0, err
    return json.loads(out)


def test_discovers_the_documented_event_and_meter_targets():
    found = exporters()
    assert set(found["events"]) == {"graphite", "elasticsearch", "kafka", "influxdb", "timescaledb"}
    assert set(found["meters"]) == set(found["events"])


def test_excludes_plugins_that_do_not_export():
    found = exporters()
    assert "apache-http" not in found["events"]
    assert "sql" not in found["meters"]


def test_lists_report_publishers_separately():
    found = exporters()
    assert set(found["reports"]) == {"mail", "slack"}


def test_picks_up_a_new_reference_without_a_code_change(tmp_path):
    (tmp_path / "newstore.md").write_text(
        "---\nplugin: newstore\nexports: [events]\n---\n\n# New store\n", encoding="utf-8"
    )
    found = exporters("--references", str(tmp_path))
    assert found["events"] == ["newstore"]
    assert found["meters"] == []


def test_human_readable_output_names_the_namespace_of_each_target():
    code, out, err = run_script("list_exporters.py")
    assert code == 0, err
    assert "events.export.kafka" in out
    assert "meters.export.kafka" in out
    assert "report.export.slack" in out


def test_reports_an_error_for_a_missing_references_directory():
    code, _, err = run_script("list_exporters.py", "--references", "/nonexistent/references")
    assert code != 0
    assert "not found" in err.lower()
