"""Behaviour of scripts/openapi_to_step.py — the OpenAPI / Swagger parser."""

from conftest import FIXTURES, run_graph, run_scenario, run_script

SPEC = FIXTURES / "orders_openapi.yaml"
SWAGGER = FIXTURES / "inventory_swagger2.json"


def test_emits_a_scenario_matching_the_schema(validate):
    graph = run_scenario("openapi_to_step.py", SPEC, "--operation", "listOrders")
    validate(graph)


def test_selects_an_operation_by_operation_id():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "listOrders")
    step = graph["steps"][0]
    assert (step["request"]["method"], step["request"]["path"]) == ("GET", "/orders")
    assert step["source"]["operationId"] == "listOrders"


def test_selects_an_operation_by_method_and_path():
    graph = run_graph("openapi_to_step.py", SPEC, "--method", "post", "--path", "/orders")
    assert graph["steps"][-1]["request"]["method"] == "POST"


def test_lists_candidates_when_the_operation_is_unknown():
    code, _, err = run_script("openapi_to_step.py", SPEC, "--operation", "listOrder")
    assert code != 0
    assert "listOrders" in err


def test_keeps_query_and_header_parameters():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "listOrders")
    request = graph["steps"][0]["request"]
    assert request["parameters"]["page"] == "1"
    assert "x-tenant" in request["headers"]


def test_turns_path_parameters_into_placeholders_and_properties():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "getOrder")
    request = graph["steps"][0]["request"]
    assert request["path"] == "/orders/${orders.order-id}"
    assert any(p["key"] == "orders.order-id" for p in graph["properties"])


def test_uses_the_documented_example_as_the_request_body():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "createOrder")
    step = next(s for s in graph["steps"] if s["source"].get("operationId") == "createOrder")
    assert '"sku": "A-1"' in step["request"]["body"]
    assert step["request"]["contentType"] == "application/json"


def test_synthesizes_a_body_from_the_schema_when_no_example_exists(validate):
    validate(run_scenario("openapi_to_step.py", SWAGGER, "--operation", "addItem"))
    graph = run_graph("openapi_to_step.py", SWAGGER, "--operation", "addItem")
    body = graph["steps"][0]["request"]["body"]
    assert '"name"' in body and '"price"' in body


def test_resolves_refs_including_nested_ones():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "createOrder", "--ignore-examples")
    created = next(s for s in graph["steps"] if s["source"].get("operationId") == "createOrder")
    body = created["request"]["body"]
    assert '"customer"' in body and '"email"' in body


def test_maps_an_api_key_scheme_to_a_header_fed_by_a_property():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "listOrders")
    request = graph["steps"][0]["request"]
    assert request["headers"]["x-api-key"] == "${orders.api-key}"
    key = next(p for p in graph["properties"] if p["key"] == "orders.api-key")
    assert key["secret"] is True


def test_maps_basic_auth_to_the_basic_auth_flag():
    graph = run_graph("openapi_to_step.py", SWAGGER, "--operation", "addItem")
    assert graph["steps"][0]["request"]["basicAuth"] is True


def test_generates_a_token_step_for_an_oauth2_operation():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "createOrder")
    token, protected = graph["steps"][0], graph["steps"][1]
    assert token["request"]["kind"] == "form"
    assert token["request"]["fields"]["grant_type"] == "client_credentials"
    assert token["request"]["fields"]["scope"] == "orders.write"
    assert token["extract"][0]["path"] == "$.access_token"
    assert protected["request"]["headers"]["authorization"] == "Bearer {access_token}"
    assert any(p["key"] == "oauth.client-secret" and p["secret"] for p in graph["properties"])


def test_seeds_the_verification_from_the_documented_success_status():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "createOrder")
    protected = graph["steps"][1]
    assert {"kind": "status", "equals": 201} in protected["verify"]


def test_takes_the_base_url_from_the_first_server():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "listOrders")
    base = next(p for p in graph["properties"] if p["key"] == "http.base-url")
    assert base["default"] == "https://orders.example.com/api/v2"


def test_builds_the_base_url_of_a_swagger_2_spec_from_host_and_base_path():
    graph = run_graph("openapi_to_step.py", SWAGGER, "--operation", "listItems")
    base = next(p for p in graph["properties"] if p["key"] == "http.base-url")
    assert base["default"] == "https://inventory.example.com/v1"


def test_handles_a_multipart_request_body():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "uploadDocument")
    request = graph["steps"][0]["request"]
    assert request["kind"] == "multipart"
    assert set(request["fields"]) == {"file", "category"}


def test_accepts_several_operations_in_one_call():
    graph = run_graph("openapi_to_step.py", SPEC, "--operation", "listOrders", "--operation", "getOrder")
    assert [s["source"]["operationId"] for s in graph["steps"]] == ["listOrders", "getOrder"]


def test_lists_every_operation_when_asked():
    code, out, _ = run_script("openapi_to_step.py", SPEC, "--list")
    assert code == 0
    assert "listOrders" in out and "GET /orders" in out


def test_reports_an_error_for_a_file_that_is_not_a_specification():
    code, _, err = run_script("openapi_to_step.py", FIXTURES / "journey.curl", "--list")
    assert code != 0
    assert "openapi" in err.lower() or "swagger" in err.lower()


def test_the_scenario_reads_path_parameters_from_the_configuration(validate):
    scenario = run_scenario("openapi_to_step.py", SPEC, "--operation", "getOrder")
    validate(scenario)
    assert "/orders/{{ config('orders.order-id') }}" in scenario
