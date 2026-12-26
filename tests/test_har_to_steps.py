"""Behaviour of scripts/har_to_steps.py — the HAR capture parser."""

import re

from conftest import FIXTURES, run_graph, run_scenario, run_script


def test_emits_a_scenario_matching_the_schema(validate):
    graph = run_scenario("har_to_steps.py", FIXTURES / "rest_crud.har")
    validate(graph)


def test_keeps_one_step_per_api_call_in_capture_order():
    graph = run_graph("har_to_steps.py", FIXTURES / "rest_crud.har")
    assert [(s["request"]["method"], s["request"]["path"]) for s in graph["steps"]] == [
        ("POST", "/api/items"),
        ("GET", "/api/items/7"),
        ("PUT", "/api/items/7"),
        ("DELETE", "/api/items/7"),
    ]


def test_drops_static_assets_by_mime_type_and_extension():
    graph = run_graph("har_to_steps.py", FIXTURES / "spa_login.har")
    paths = [s["request"]["path"] for s in graph["steps"]]
    assert not [p for p in paths if p.endswith((".js", ".css", ".png", ".html"))]
    assert {d["reason"] for d in graph["dropped"]} >= {"static-asset"}


def test_deduplicates_identical_requests():
    graph = run_graph("har_to_steps.py", FIXTURES / "spa_login.har")
    cart_steps = [s for s in graph["steps"] if s["request"]["path"].startswith("/api/cart")]
    assert len(cart_steps) == 1
    assert any(d["reason"] == "duplicate" for d in graph["dropped"])


def test_drops_websocket_and_sse_with_a_reason():
    graph = run_graph("har_to_steps.py", FIXTURES / "spa_login.har")
    reasons = {d["reason"] for d in graph["dropped"]}
    assert "websocket" in reasons
    assert "sse" in reasons
    assert any("coming soon" in w for w in graph["warnings"])


def test_keeps_the_http_version_of_each_request():
    graph = run_graph("har_to_steps.py", FIXTURES / "spa_login.har")
    versions = {s["request"]["path"]: s["request"]["httpVersion"] for s in graph["steps"]}
    assert versions["/api/login"] == "HTTP_2_0"


def test_parametrizes_the_base_url_as_a_property():
    graph = run_graph("har_to_steps.py", FIXTURES / "rest_crud.har")
    keys = {p["key"]: p for p in graph["properties"]}
    assert keys["http.base-url"]["default"] == "http://localhost:8080"
    assert graph["scenario"]["connection"]["url"] == "${http.base-url}"


def test_detects_a_token_flowing_from_a_response_into_later_requests():
    graph = run_graph("har_to_steps.py", FIXTURES / "spa_login.har")
    steps = {s["request"]["path"]: s for s in graph["steps"]}
    extracted = steps["/api/login"]["extract"]
    assert [e["path"] for e in extracted] == ["$.access_token"]
    name = extracted[0]["name"]
    assert f"{{{name}}}" in steps["/api/orders"]["request"]["headers"]["authorization"]


def test_seeds_a_status_assertion_from_the_captured_response():
    graph = run_graph("har_to_steps.py", FIXTURES / "rest_crud.har")
    created = next(s for s in graph["steps"] if s["request"]["method"] == "POST")
    assert {"kind": "status", "equals": 201} in created["verify"]


def test_keeps_request_bodies_and_their_content_type():
    graph = run_graph("har_to_steps.py", FIXTURES / "rest_crud.har")
    created = next(s for s in graph["steps"] if s["request"]["method"] == "POST")
    assert created["request"]["kind"] == "simple"
    assert created["request"]["contentType"] == "application/json"
    assert '"name": "x"' in created["request"]["body"] or '"name":"x"' in created["request"]["body"]


def test_drops_requests_to_other_hosts_and_non_http_schemes():
    graph = run_graph("har_to_steps.py", FIXTURES / "noisy.har", "--host", "api.example.com")
    hosts_kept = [s["request"]["path"] for s in graph["steps"]]
    assert all(p.startswith("/v1/") for p in hosts_kept), hosts_kept
    assert any(d["reason"] == "unsupported-scheme" for d in graph["dropped"])


def test_ignores_not_modified_responses_as_duplicates():
    graph = run_graph("har_to_steps.py", FIXTURES / "noisy.har", "--host", "api.example.com")
    assert len([s for s in graph["steps"] if s["request"]["path"] == "/v1/products"]) == 1


def test_scenario_name_can_be_set():
    graph = run_graph(
        "har_to_steps.py", FIXTURES / "rest_crud.har",
        "--scenario-name", "items-crud",
    )
    assert graph["scenario"]["name"] == "items-crud"


def test_reports_a_readable_error_for_a_file_that_is_not_a_har():
    code, _, err = run_script("har_to_steps.py", FIXTURES / "rest_crud.har.missing")
    assert code != 0
    assert "har" in err.lower() or "not found" in err.lower()


def test_the_scenario_reuses_the_connection_and_reads_the_token_of_an_earlier_response():
    scenario = run_scenario("har_to_steps.py", FIXTURES / "spa_login.har")
    assert "keepConnectionAlive: true" in scenario
    assert scenario.count("- netty.http:") == 1
    assert "- netty.httpWith:" in scenario
    assert "- netty.closeHttp:" in scenario
    assert "{{ input.response.body.access_token }}" in scenario or "input.input" in scenario
    assert re.search(r"deserialize: \"?json\"?", scenario)


def test_the_scenario_lists_the_dropped_requests_as_comments():
    scenario = run_scenario("har_to_steps.py", FIXTURES / "spa_login.har")
    comments = [line for line in scenario.splitlines() if line.startswith("#")]
    assert any("coming soon" in line for line in comments)
    assert any("Dropped" in line and "websocket" in line for line in comments)


def test_the_json_format_prints_the_scenario_and_the_notes_apart():
    import json

    code, out, err = run_script("har_to_steps.py", FIXTURES / "spa_login.har", "--format", "json")
    assert code == 0, err
    scenario = json.loads(out)
    assert scenario["qalipsis"] == 1 and scenario["load"]
    assert "Dropped" in err
