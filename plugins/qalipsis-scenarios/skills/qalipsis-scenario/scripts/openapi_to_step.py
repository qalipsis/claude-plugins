#!/usr/bin/env python3
"""Turns an OpenAPI 3.x or Swagger 2.0 operation into QALIPSIS step(s).

A specification already states the method, the path, the parameters, the body shape and the
expected statuses. Reading it mechanically means the generated step matches the contract instead
of matching a guess, and the assertions come from the documented responses.

Usage:
    python3 openapi_to_step.py spec.yaml --list
    python3 openapi_to_step.py spec.yaml --operation createOrder [--operation getOrder]
    python3 openapi_to_step.py spec.yaml --method get --path /orders
"""

from __future__ import annotations

import argparse
import difflib
import json
import pathlib
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from _scenario import (  # noqa: E402
    FORM_MIME, MULTIPART_MIME, add_property, emit, fail, kebab, new_graph, step_id,
)

JSON_MIMES = ("application/json", "application/problem+json", "text/json")
SAMPLES = {
    ("string", None): "string",
    ("string", "date-time"): "2026-01-01T00:00:00Z",
    ("string", "date"): "2026-01-01",
    ("string", "uuid"): "00000000-0000-0000-0000-000000000000",
    ("string", "email"): "user@example.com",
    ("string", "binary"): "@/path/to/file",
    ("integer", None): 1,
    ("number", None): 1.0,
    ("boolean", None): True,
}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Convert OpenAPI operations into a declarative QALIPSIS scenario (YAML).")
    parser.add_argument("spec", help="path to the OpenAPI 3.x or Swagger 2.0 document (YAML or JSON)")
    parser.add_argument("--operation", action="append", default=[], help="operationId, repeatable")
    parser.add_argument("--method", help="HTTP method, used with --path when there is no operationId")
    parser.add_argument("--path", help="templated path, used with --method")
    parser.add_argument("--list", action="store_true", help="list the operations and exit")
    parser.add_argument("--ignore-examples", action="store_true", help="synthesize bodies from the schema")
    parser.add_argument("--scenario-name", help="kebab-case scenario name")
    parser.add_argument("--format", choices=("yaml", "json", "graph"), default="yaml",
                        help="format of the scenario (default: yaml); graph prints the parsed journey")
    return parser.parse_args(argv)


def load_spec(path: str) -> dict:
    file = pathlib.Path(path)
    if not file.is_file():
        fail(f"Specification not found: {path}")
    text = file.read_text(encoding="utf-8", errors="replace")
    document = None
    try:
        document = json.loads(text)
    except json.JSONDecodeError:
        try:
            import yaml
        except ImportError:
            fail("This specification is not JSON and PyYAML is missing; install it with 'pip install pyyaml'.")
        try:
            document = yaml.safe_load(text)
        except Exception as error:  # noqa: BLE001 - yaml raises several error types
            fail(
                f"{path} is neither valid JSON nor valid YAML, so it is not an OpenAPI or Swagger "
                f"specification: {error}"
            )
    if not isinstance(document, dict) or not ("openapi" in document or "swagger" in document):
        fail(f"{path} has no 'openapi' or 'swagger' version field, so it is not an API specification.")
    return document


class Spec:
    """An OpenAPI 3.x or Swagger 2.0 document, with the differences between them smoothed over."""

    def __init__(self, document: dict):
        self.document = document
        self.is_v2 = "swagger" in document
        self.title = document.get("info", {}).get("title", "api")

    def resolve(self, node, seen: tuple = ()):  # noqa: ANN001 - recursive JSON
        """Follows local $refs and merges allOf, so callers never see a reference."""
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"]
                if not ref.startswith("#/"):
                    fail(f"Only local $refs are supported, found: {ref}")
                if ref in seen:
                    return {}
                target = self.document
                for part in ref[2:].split("/"):
                    target = target.get(part.replace("~1", "/").replace("~0", "~"), {})
                return self.resolve(target, seen + (ref,))
            if "allOf" in node:
                merged: dict = {"type": "object", "properties": {}, "required": []}
                for part in node["allOf"]:
                    resolved = self.resolve(part, seen)
                    merged["properties"].update(resolved.get("properties", {}))
                    merged["required"].extend(resolved.get("required", []))
                for key, value in node.items():
                    if key != "allOf":
                        merged[key] = value
                return merged
            return {key: self.resolve(value, seen) for key, value in node.items()}
        if isinstance(node, list):
            return [self.resolve(item, seen) for item in node]
        return node

    def base_url(self) -> str:
        if self.is_v2:
            scheme = (self.document.get("schemes") or ["https"])[0]
            host = self.document.get("host", "localhost")
            return f"{scheme}://{host}{self.document.get('basePath', '')}"
        servers = self.document.get("servers") or [{"url": "http://localhost:8080"}]
        return servers[0].get("url", "http://localhost:8080")

    def operations(self) -> list[dict]:
        found = []
        for path, item in (self.document.get("paths") or {}).items():
            shared = item.get("parameters", []) if isinstance(item, dict) else []
            for method, operation in (item or {}).items():
                if method.lower() not in ("get", "put", "post", "delete", "patch", "head", "options"):
                    continue
                found.append({
                    "id": operation.get("operationId") or f"{method.lower()}-{kebab(path)}",
                    "method": method.upper(),
                    "path": path,
                    "operation": operation,
                    "shared_parameters": shared,
                    "summary": operation.get("summary", ""),
                })
        return found

    def security_schemes(self) -> dict:
        if self.is_v2:
            return self.document.get("securityDefinitions") or {}
        return (self.document.get("components") or {}).get("securitySchemes") or {}

    def global_security(self) -> list:
        return self.document.get("security") or []


def sample_for(schema: dict, depth: int = 0):
    """Builds the smallest realistic value a schema allows, for a body the user then confirms."""
    if not isinstance(schema, dict) or depth > 6:
        return "string"
    for key in ("example", "default"):
        if key in schema:
            return schema[key]
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    declared = schema.get("type")
    if declared == "object" or "properties" in schema:
        return {
            name: sample_for(child, depth + 1)
            for name, child in (schema.get("properties") or {}).items()
        }
    if declared == "array":
        return [sample_for(schema.get("items") or {}, depth + 1)]
    return SAMPLES.get((declared, schema.get("format")), SAMPLES.get((declared, None), "string"))


def body_from(spec: Spec, operation: dict, parameters: list, ignore_examples: bool) -> tuple[str, dict]:
    """Returns (kind, request fragment) for the operation's request body."""
    if spec.is_v2:
        body_param = next((p for p in parameters if p.get("in") == "body"), None)
        form_params = [p for p in parameters if p.get("in") == "formData"]
        consumes = (operation.get("consumes") or ["application/json"])[0]
        if form_params:
            kind = "multipart" if consumes == MULTIPART_MIME else "form"
            return kind, {"fields": {p["name"]: str(sample_for(p)) for p in form_params}}
        if body_param:
            schema = spec.resolve(body_param.get("schema") or {})
            return "simple", {
                "body": json.dumps(sample_for(schema), indent=2),
                "contentType": consumes,
            }
        return "simple", {}

    request_body = spec.resolve(operation.get("requestBody") or {})
    content = request_body.get("content") or {}
    for mime, media in content.items():
        schema = media.get("schema") or {}
        if mime == MULTIPART_MIME:
            return "multipart", {"fields": {
                name: str(sample_for(child)) for name, child in (schema.get("properties") or {}).items()
            }}
        if mime == FORM_MIME:
            return "form", {"fields": {
                name: str(sample_for(child)) for name, child in (schema.get("properties") or {}).items()
            }}
        if any(mime.startswith(json_mime) for json_mime in JSON_MIMES) or "json" in mime:
            example = None if ignore_examples else media.get("example")
            if example is None and not ignore_examples:
                examples = media.get("examples") or {}
                first = next(iter(examples.values()), None)
                example = (first or {}).get("value") if isinstance(first, dict) else None
            payload = example if example is not None else sample_for(schema)
            return "simple", {"body": json.dumps(payload, indent=2), "contentType": mime}
    return "simple", {}


def success_status(operation: dict) -> int | None:
    statuses = [int(code) for code in (operation.get("responses") or {}) if str(code).isdigit()]
    successes = sorted(code for code in statuses if 200 <= code < 300)
    return successes[0] if successes else None


def applicable_security(spec: Spec, operation: dict) -> list:
    return operation.get("security", spec.global_security())


def prefix_of(spec: Spec) -> str:
    """Property prefix derived from the API title, e.g. 'Orders API' -> 'orders'."""
    words = [w for w in kebab(spec.title).split("-") if w and w not in ("api", "service", "rest")]
    return words[0] if words else "api"


def add_token_step(graph: dict, spec: Spec, scheme: dict, scopes: list, taken_ids: set) -> dict:
    """Adds the OAuth2 client-credentials token step once, and returns it."""
    existing = next((s for s in graph["steps"] if s.get("source", {}).get("securityScheme", "").startswith("oauth2")), None)
    if existing:
        return existing
    flows = scheme.get("flows") or {}
    flow = flows.get("clientCredentials") or flows.get("password") or flows.get("authorizationCode") or {}
    token_url = flow.get("tokenUrl") or scheme.get("tokenUrl") or "/oauth/token"
    parts = urlsplit(token_url)
    grant = "client_credentials" if "clientCredentials" in flows or spec.is_v2 else next(iter(flows), "client_credentials")
    fields = {
        "grant_type": "client_credentials" if grant == "clientCredentials" else grant,
        "client_id": add_property(graph, "oauth.client-id", default="load-test", description="OAuth2 client id"),
        "client_secret": add_property(graph, "oauth.client-secret", secret=True, description="OAuth2 client secret"),
    }
    if scopes:
        fields["scope"] = " ".join(scopes)
    step = {
        "id": step_id("POST", "oauth-token", taken_ids),
        "source": {"type": "openapi", "securityScheme": "oauth2.clientCredentials", "order": 0},
        "request": {
            "kind": "form",
            "method": "POST",
            "path": parts.path or "/oauth/token",
            "httpVersion": "HTTP_1_1",
            "headers": {},
            "parameters": {},
            "fields": fields,
        },
        "connectionOverride": None,
        "extract": [{"name": "access_token", "from": "body", "path": "$.access_token"}],
        "verify": [{"kind": "status", "equals": 200}],
        "optOut": None,
    }
    if parts.netloc:
        token_base = add_property(
            graph, "oauth.token-url", default=f"{parts.scheme}://{parts.netloc}",
            description="Base URL of the authorization server",
        )
        step["connectionOverride"] = {"url": token_base}
    graph["steps"].insert(0, step)
    return step


def build_step(graph: dict, spec: Spec, selected: dict, args, taken_ids: set) -> None:
    operation = selected["operation"]
    parameters = [spec.resolve(p) for p in (selected["shared_parameters"] + (operation.get("parameters") or []))]
    prefix = prefix_of(spec)

    request: dict = {
        "method": selected["method"],
        "path": selected["path"],
        "httpVersion": "HTTP_1_1",
        "headers": {},
        "parameters": {},
    }
    for parameter in parameters:
        location, name = parameter.get("in"), parameter.get("name")
        if not name or location in (None, "body", "formData"):
            continue
        schema = parameter.get("schema") or parameter
        sample = sample_for(schema)
        if location == "query":
            request["parameters"][name] = str(sample)
        elif location == "header":
            request["headers"][name.lower()] = add_property(
                graph, f"{prefix}.{kebab(name)}", default=str(sample),
                description=f"Header {name} of {selected['id']}",
            )
        elif location == "path":
            placeholder = add_property(
                graph, f"{prefix}.{kebab(name)}", default=str(sample),
                description=f"Path parameter {name} of {selected['id']}",
            )
            request["path"] = request["path"].replace("{" + name + "}", placeholder)

    kind, fragment = body_from(spec, operation, parameters, args.ignore_examples)
    request["kind"] = kind
    request.update(fragment)

    token_step = None
    for requirement in applicable_security(spec, operation):
        for scheme_name, scopes in (requirement or {}).items():
            scheme = spec.resolve((spec.security_schemes() or {}).get(scheme_name) or {})
            kind_of_scheme = (scheme.get("type") or "").lower()
            if kind_of_scheme == "apikey":
                placeholder = add_property(
                    graph, f"{prefix}.api-key", secret=True, description=f"API key for {spec.title}",
                )
                if scheme.get("in") == "query":
                    request["parameters"][scheme.get("name", "api_key")] = placeholder
                else:
                    request["headers"][scheme.get("name", "X-Api-Key").lower()] = placeholder
            elif kind_of_scheme in ("basic", "http") and scheme.get("scheme", "basic").lower() == "basic":
                request["basicAuth"] = True
                add_property(graph, f"{prefix}.username", default="user", description="Basic auth user")
                add_property(graph, f"{prefix}.password", secret=True, description="Basic auth password")
            elif kind_of_scheme in ("oauth2", "openidconnect"):
                token_step = add_token_step(graph, spec, scheme, list(scopes or []), taken_ids)
                request["headers"]["authorization"] = "Bearer {access_token}"
            elif kind_of_scheme == "http" and scheme.get("scheme", "").lower() == "bearer":
                request["headers"]["authorization"] = "Bearer " + add_property(
                    graph, f"{prefix}.bearer-token", secret=True, description="Bearer token",
                )

    status = success_status(operation)
    graph["steps"].append({
        "id": step_id(selected["method"], selected["path"], taken_ids),
        "source": {
            "type": "openapi",
            "operationId": selected["id"],
            "order": len(graph["steps"]),
        },
        "request": request,
        "connectionOverride": None,
        "verify": [{"kind": "status", "equals": status}] if status else [],
        "optOut": None,
    })
    if token_step:
        graph["warnings"].append(
            f"Operation {selected['id']} needs OAuth2: a token step was generated before it. "
            "Confirm whether every minion should fetch its own token."
        )


def select(spec: Spec, args) -> list[dict]:
    operations = spec.operations()
    if args.operation:
        by_id = {o["id"]: o for o in operations}
        selected = []
        for wanted in args.operation:
            if wanted in by_id:
                selected.append(by_id[wanted])
                continue
            close = difflib.get_close_matches(wanted, by_id, n=5, cutoff=0.4) or sorted(by_id)[:10]
            fail(
                f"No operation '{wanted}' in this specification. Closest candidates:\n  "
                + "\n  ".join(f"{name} ({by_id[name]['method']} {by_id[name]['path']})" for name in close)
            )
        return selected
    if args.method and args.path:
        wanted = (args.method.upper(), args.path)
        found = [o for o in operations if (o["method"], o["path"]) == wanted]
        if not found:
            paths = sorted({f"{o['method']} {o['path']}" for o in operations})
            fail(f"No operation {wanted[0]} {wanted[1]}. Available:\n  " + "\n  ".join(paths))
        return found
    fail("Pass --operation <operationId>, or --method and --path, or --list to see what is available.")


def main(argv=None) -> None:
    args = parse_args(argv)
    spec = Spec(load_spec(args.spec))

    if args.list:
        for operation in spec.operations():
            summary = f" — {operation['summary']}" if operation["summary"] else ""
            print(f"{operation['id']}\t{operation['method']} {operation['path']}{summary}")
        return

    selected = select(spec, args)
    name = args.scenario_name or kebab(spec.title, "api-journey")
    graph = new_graph(name, description=f"Journey derived from {spec.title}")
    taken_ids: set[str] = set()
    for operation in selected:
        build_step(graph, spec, operation, args, taken_ids)

    placeholder = add_property(
        graph, "http.base-url", default=spec.base_url(), description="Base URL of the system under test",
    )
    graph["scenario"]["connection"] = {"url": placeholder, "version": "HTTP_1_1", "keepConnectionAlive": True}
    emit(graph, args.format)


if __name__ == "__main__":
    main()
