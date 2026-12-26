"""Shared helpers for the parsers of QALIPSIS scenario inputs.

The parsers (HAR, cURL, OpenAPI) collect the HTTP calls of a journey into a small in-memory
model, then emit it as a declarative QALIPSIS scenario: the YAML format described by
references/scenario.schema.json, the same format the skill writes. Keeping the conversion in one
place is what lets the skill treat the three inputs identically.
"""

from __future__ import annotations

import json
import re
import sys
from urllib.parse import urlsplit

FORMAT_VERSION = 1

STATIC_EXTENSIONS = (
    ".js", ".mjs", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".avif",
    ".ico", ".woff", ".woff2", ".ttf", ".otf", ".eot", ".map", ".html", ".htm", ".pdf",
    ".mp4", ".webm", ".mp3", ".wasm",
)

STATIC_MIME_PREFIXES = ("image/", "font/", "video/", "audio/")

STATIC_MIME_TYPES = (
    "text/css", "text/html", "application/javascript", "text/javascript",
    "application/x-javascript", "application/font-woff", "application/wasm",
)

# Headers that describe the capturing browser or the transport, not the API call.
NOISE_HEADERS = {
    "host", "connection", "content-length", "accept-encoding", "accept-language",
    "user-agent", "referer", "origin", "pragma", "cache-control", "dnt", "te",
    "upgrade-insecure-requests", "if-none-match", "if-modified-since", "priority",
}

FORM_MIME = "application/x-www-form-urlencoded"
MULTIPART_MIME = "multipart/form-data"
SSE_MIME = "text/event-stream"


def fail(message: str, code: int = 2) -> None:
    """Prints an actionable error and stops: the skill reports these to the user verbatim."""
    print(message, file=sys.stderr)
    raise SystemExit(code)


def kebab(text: str, fallback: str = "step") -> str:
    """Kebab-cases a name, keeping camelCase word boundaries: orderId -> order-id."""
    split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", text)
    slug = re.sub(r"[^a-z0-9]+", "-", split.lower()).strip("-")
    slug = re.sub(r"-{2,}", "-", slug)
    return slug or fallback


def step_id(method: str, path: str, taken: set[str]) -> str:
    """Builds a unique, readable, kebab-case step id, e.g. post-api-orders."""
    base = kebab(f"{method} {path}".replace("/", " "), "step")
    base = base[:60].strip("-")
    candidate, index = base, 2
    while candidate in taken:
        candidate = f"{base}-{index}"
        index += 1
    taken.add(candidate)
    return candidate


def is_static(path: str, mime: str | None) -> bool:
    clean = path.split("?")[0].lower()
    if clean.endswith(STATIC_EXTENSIONS):
        return True
    if not mime:
        return False
    mime = mime.split(";")[0].strip().lower()
    return mime.startswith(STATIC_MIME_PREFIXES) or mime in STATIC_MIME_TYPES


def http_version(raw: str | None) -> str:
    """Maps a HAR/cURL HTTP version to the version of the Netty HTTP steps."""
    if raw and "2" in raw:
        return "HTTP_2_0"
    return "HTTP_1_1"


def request_kind(content_type: str | None) -> str:
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime == FORM_MIME:
        return "form"
    if mime == MULTIPART_MIME:
        return "multipart"
    return "simple"


def base_url(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def clean_headers(headers: dict[str, str]) -> dict[str, str]:
    """Lowercases header names and removes the ones that describe the browser, not the API."""
    kept = {}
    for name, value in headers.items():
        lowered = name.lower()
        if lowered in NOISE_HEADERS or lowered.startswith(("sec-", ":")):
            continue
        kept[lowered] = value
    return kept


def new_graph(name: str, description: str | None = None) -> dict:
    """Creates the in-memory model of a journey, converted into a scenario by emit()."""
    graph: dict = {
        "scenario": {"name": kebab(name, "scenario")},
        "steps": [],
        "dropped": [],
        "properties": [],
        "warnings": [],
    }
    if description:
        graph["scenario"]["description"] = description
    return graph


def add_property(graph: dict, key: str, default=None, secret: bool = False, description: str | None = None) -> str:
    """Registers a property once and returns its placeholder, so steps never inline a value."""
    for existing in graph["properties"]:
        if existing["key"] == key:
            return "${" + key + "}"
    entry: dict = {"key": key, "secret": secret}
    if secret:
        entry["env"] = key.upper().replace(".", "_").replace("-", "_")
        entry["default"] = None
    else:
        entry["default"] = default
    if description:
        entry["description"] = description
    graph["properties"].append(entry)
    return "${" + key + "}"


def drop(graph: dict, url: str, reason: str, detail: str | None = None) -> None:
    entry = {"url": url, "reason": reason}
    if detail:
        entry["detail"] = detail
    graph["dropped"].append(entry)


def warn_unsupported_streaming(graph: dict) -> None:
    """WebSocket and SSE have no step yet; the user has to know what was left out."""
    streaming = [d for d in graph["dropped"] if d["reason"] in ("websocket", "sse")]
    if streaming:
        kinds = ", ".join(sorted({d["reason"] for d in streaming}))
        graph["warnings"].append(
            f"Dropped {len(streaming)} request(s) ({kinds}): QALIPSIS has no WebSocket or "
            "SSE step, support is coming soon."
        )


PROPERTY_PLACEHOLDER = re.compile(r"\$\{([^}]+)\}")
EXTRACTED_PLACEHOLDER = re.compile(r"(?<!\{)\{([A-Za-z_][A-Za-z0-9_]*)\}(?!\})")
CEL_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
JSON_PATH_PART = re.compile(r"\.([^.\[]+)|\[(\d+)\]")


def cel_path(json_path: str) -> str:
    """Converts a JSON path of the parsers ($.data.items[0].id) into a CEL path (.data.items[0].id)."""
    parts = []
    for name, index in JSON_PATH_PART.findall(json_path[1:]):
        if index:
            parts.append(f"[{index}]")
        elif CEL_IDENTIFIER.fullmatch(name):
            parts.append(f".{name}")
        else:
            parts.append(f"[{json.dumps(name)}]")
    return "".join(parts)


class _Templates:
    """Rewrites the placeholders of the model into the {{ }} expressions of a declarative scenario."""

    def __init__(self, graph: dict):
        self.secrets = {p["key"] for p in graph["properties"] if p.get("secret")}

    def property(self, key: str) -> str:
        function = "secret" if key in self.secrets else "config"
        return f"{function}('{key}')"

    def text(self, text: str, extracted: dict[str, str]) -> str:
        """Replaces ${key} with the configuration or the secret, and {name} with an extracted value."""
        text = PROPERTY_PLACEHOLDER.sub(lambda m: "{{ " + self.property(m.group(1)) + " }}", text)
        return EXTRACTED_PLACEHOLDER.sub(
            lambda m: "{{ " + extracted[m.group(1)] + " }}" if m.group(1) in extracted else m.group(0), text
        )

    def tree(self, value, extracted: dict[str, str]):
        if isinstance(value, str):
            return self.text(value, extracted)
        if isinstance(value, dict):
            return {k: self.tree(v, extracted) for k, v in value.items()}
        if isinstance(value, list):
            return [self.tree(v, extracted) for v in value]
        return value


def _configuration(graph: dict) -> dict:
    configuration = {}
    for entry in graph["properties"]:
        declaration: dict = {}
        if entry.get("secret"):
            declaration["secret"] = True
        elif entry.get("default") is not None:
            declaration["default"] = str(entry["default"])
        if entry.get("description"):
            declaration["description"] = entry["description"]
        configuration[entry["key"]] = declaration
    return configuration


def _extracted_values(steps: list[dict], position: int) -> dict[str, str]:
    """Locates the values extracted by the earlier steps from the input of the step at `position`.

    Each HTTP step forwards its input under `input`, and the verify steps forward their input
    unchanged: the output of the step `p` is therefore reached from the step `position` by
    `input` followed by one `.input` for each HTTP step in between.
    """
    extracted = {}
    for producer in range(position):
        for extract in steps[producer].get("extract") or []:
            hops = ".input" * (position - 1 - producer)
            extracted[extract["name"]] = f"input{hops}.response.body{cel_path(extract['path'])}"
    return extracted


def _request(step: dict, templates: _Templates, extracted: dict[str, str], basic_auth: str | None) -> dict:
    source = step["request"]
    request: dict = {}
    if source.get("kind", "simple") != "simple":
        request["kind"] = source["kind"]
    request["method"] = source.get("method", "GET")
    request["uri"] = source.get("path", "/")
    headers = dict(source.get("headers") or {})
    if source.get("basicAuth") and basic_auth:
        headers["authorization"] = basic_auth
    for key in ("parameters", "fields"):
        if source.get(key):
            request[key] = source[key]
    if headers:
        request["headers"] = headers
    for key in ("body", "contentType"):
        if source.get(key):
            request[key] = source[key]
    return templates.tree(request, extracted)


def _basic_auth(graph: dict, templates: _Templates) -> str | None:
    keys = [p["key"] for p in graph["properties"]]
    user = next((k for k in keys if k.endswith(".username")), None)
    password = next((k for k in keys if k.endswith(".password")), None)
    if not (user and password):
        return None
    return "Basic {{ base64(" + templates.property(user) + " + ':' + " + templates.property(password) + ") }}"


def to_scenario(graph: dict) -> dict:
    """Converts the model of a journey into a declarative scenario, as described by the schema."""
    templates = _Templates(graph)
    basic_auth = _basic_auth(graph, templates)
    scenario: dict = {"name": graph["scenario"]["name"]}
    if graph["scenario"].get("description"):
        scenario["description"] = graph["scenario"]["description"]
    if graph["properties"]:
        scenario["configuration"] = _configuration(graph)
    connection = graph["scenario"].get("connection")
    if connection:
        scenario["defaults"] = {"netty": {"httpConnection": templates.tree(connection, {})}}

    load: list = []
    owners: dict[str, str] = {}
    for position, step in enumerate(graph["steps"]):
        extracted = _extracted_values(graph["steps"], position)
        options: dict = {"name": step["id"]}
        override = step.get("connectionOverride")
        connection_key = json.dumps(override, sort_keys=True) if override else ""
        if connection_key in owners:
            options["step"] = owners[connection_key]
            step_type = "netty.httpWith"
        else:
            owners[connection_key] = step["id"]
            step_type = "netty.http"
            if override:
                options["connect"] = templates.tree({**override, "keepConnectionAlive": True}, {})
        options["request"] = _request(step, templates, extracted, basic_auth)
        if step.get("extract"):
            options["deserialize"] = "json"
        load.append({step_type: options})
        for verification in step.get("verify") or []:
            if verification.get("kind") == "status":
                load.append({"verify": {
                    "name": f"{step['id']}-status",
                    "that": f"input.response.statusCode == {verification['equals']}",
                }})
    for owner in owners.values():
        load.append({"netty.closeHttp": {"name": f"close-{owner}", "step": owner}})
    return {"qalipsis": FORMAT_VERSION, "scenario": scenario, "load": load}


def _yaml_scalar(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    # A JSON string is a valid double-quoted YAML scalar, whatever it contains.
    return json.dumps(value, ensure_ascii=False)


def _yaml_lines(value, indent: int) -> list[str]:
    pad = " " * indent
    lines: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if isinstance(child, (dict, list)) and child:
                lines.append(f"{pad}{key}:")
                lines.extend(_yaml_lines(child, indent + 2))
            else:
                lines.append(f"{pad}{key}: {_yaml_scalar(child) if not isinstance(child, (dict, list)) else ('{}' if isinstance(child, dict) else '[]')}")
    else:
        for child in value:
            if isinstance(child, (dict, list)) and child:
                nested = _yaml_lines(child, indent + 2)
                lines.append(f"{pad}- {nested[0].lstrip()}")
                lines.extend(nested[1:])
            else:
                lines.append(f"{pad}- {_yaml_scalar(child)}")
    return lines


def to_yaml(document: dict, comments: list[str]) -> str:
    """Writes a document in block YAML, with every text quoted so that no value changes its type."""
    header = [f"# {line}" for line in comments]
    return "\n".join(header + _yaml_lines(document, 0)) + "\n"


def emit(graph: dict, output_format: str = "yaml") -> None:
    """Prints the scenario of the journey; the dropped requests and the warnings go to comments.

    The format `graph` prints the parsed journey itself, before its translation into a scenario:
    it is what the tests of the parsers assert on.
    """
    if output_format == "graph":
        json.dump(graph, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
        return
    scenario = to_scenario(graph)
    notes = [f"Warning: {w}" for w in graph["warnings"]]
    notes += [
        f"Dropped {d['url']}: {d['reason']}" + (f" ({d['detail']})" if d.get("detail") else "")
        for d in graph["dropped"]
    ]
    if output_format == "json":
        json.dump(scenario, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
        for note in notes:
            print(note, file=sys.stderr)
    else:
        sys.stdout.write(to_yaml(scenario, notes))
