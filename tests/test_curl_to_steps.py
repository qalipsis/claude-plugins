"""Behaviour of scripts/curl_to_steps.py — the cURL command parser."""

from conftest import FIXTURES, run_graph, run_scenario, run_script


def test_emits_a_scenario_matching_the_schema(validate):
    graph = run_scenario("curl_to_steps.py", FIXTURES / "journey.curl")
    validate(graph)


def test_keeps_one_step_per_command_in_order():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    assert [(s["request"]["method"], s["request"]["path"]) for s in graph["steps"]] == [
        ("POST", "/api/login"),
        ("GET", "/api/cart"),
        ("GET", "/api/profile"),
        ("POST", "/oauth/token"),
        ("POST", "/api/documents"),
    ]


def test_reads_commands_from_stdin():
    graph = run_graph("curl_to_steps.py", "-", stdin="curl -X DELETE https://api.example.com/items/7\n")
    assert graph["steps"][0]["request"]["method"] == "DELETE"
    assert graph["steps"][0]["request"]["path"] == "/items/7"


def test_keeps_headers_without_the_noise():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    cart = next(s for s in graph["steps"] if s["request"]["path"] == "/api/cart")
    assert cart["request"]["headers"]["authorization"] == "Bearer TOKEN-123"


def test_splits_the_query_string_into_parameters():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    cart = next(s for s in graph["steps"] if s["request"]["path"] == "/api/cart")
    assert cart["request"]["parameters"] == {"page": "1", "size": "50"}


def test_keeps_a_json_body_as_a_simple_request():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    login = next(s for s in graph["steps"] if s["request"]["path"] == "/api/login")
    assert login["request"]["kind"] == "simple"
    assert login["request"]["contentType"] == "application/json"
    assert '"user":"joe"' in login["request"]["body"]


def test_turns_a_urlencoded_body_into_form_fields():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    token = next(s for s in graph["steps"] if s["request"]["path"] == "/oauth/token")
    assert token["request"]["kind"] == "form"
    assert token["request"]["fields"] == {"grant_type": "client_credentials", "scope": "cart.read"}


def test_turns_file_uploads_into_a_multipart_request():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    upload = next(s for s in graph["steps"] if s["request"]["path"] == "/api/documents")
    assert upload["request"]["kind"] == "multipart"
    assert upload["request"]["fields"]["category"] == "invoices"
    assert upload["request"]["fields"]["file"] == "@/tmp/invoice.pdf"


def test_maps_basic_auth_credentials_to_properties():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    profile = next(s for s in graph["steps"] if s["request"]["path"] == "/api/profile")
    assert profile["request"]["basicAuth"] is True
    keys = {p["key"]: p for p in graph["properties"]}
    assert keys["http.username"]["default"] == "joe"
    assert keys["http.password"]["secret"] is True
    assert keys["http.password"]["default"] is None


def test_honours_the_http2_flag():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    versions = {s["request"]["path"]: s["request"]["httpVersion"] for s in graph["steps"]}
    assert versions["/api/login"] == "HTTP_2_0"
    assert versions["/api/profile"] == "HTTP_1_1"


def test_drops_websocket_and_sse_commands_with_a_warning():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    assert {d["reason"] for d in graph["dropped"]} == {"websocket", "sse"}
    assert any("coming soon" in w for w in graph["warnings"])


def test_parametrizes_the_base_url():
    graph = run_graph("curl_to_steps.py", FIXTURES / "journey.curl")
    keys = {p["key"]: p for p in graph["properties"]}
    assert keys["http.base-url"]["default"] == "https://shop.example.com"
    assert graph["scenario"]["connection"]["url"] == "${http.base-url}"


def test_reports_an_error_when_the_input_has_no_curl_command():
    code, _, err = run_script("curl_to_steps.py", "-", stdin="wget https://example.com\n")
    assert code != 0
    assert "curl" in err.lower()


def test_the_scenario_reads_basic_auth_credentials_from_the_configuration_and_the_secrets():
    scenario = run_scenario("curl_to_steps.py", FIXTURES / "journey.curl")
    assert "Basic {{ base64(config('" in scenario and "secret('" in scenario
