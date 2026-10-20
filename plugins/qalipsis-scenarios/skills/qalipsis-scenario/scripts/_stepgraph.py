"""Shared helpers for the QALIPSIS step-graph parsers.

The parsers (HAR, cURL, OpenAPI) all emit the same JSON document, described by
references/step-graph.schema.json. Keeping the shape in one place is what lets the skill treat
the three inputs identically.
"""

from __future__ import annotations

import json
import re
import sys
from urllib.parse import urlsplit

SCHEMA_VERSION = 1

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
    """Maps a HAR/cURL HTTP version to the enum used in the step graph."""
    if raw and "2" in raw:
        return "HTTP_2"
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


def new_graph(name: str, package: str | None = None, description: str | None = None) -> dict:
    graph: dict = {
        "version": SCHEMA_VERSION,
        "scenario": {"name": kebab(name, "scenario")},
        "steps": [],
        "dropped": [],
        "joins": [],
        "properties": [],
        "export": {"events": [], "meters": []},
        "factoryTags": {},
        "reports": [],
        "warnings": [],
    }
    if package:
        graph["scenario"]["package"] = package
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
    """WebSocket and SSE are out of scope in 0.18.f; the user has to know what was left out."""
    streaming = [d for d in graph["dropped"] if d["reason"] in ("websocket", "sse")]
    if streaming:
        kinds = ", ".join(sorted({d["reason"] for d in streaming}))
        graph["warnings"].append(
            f"Dropped {len(streaming)} request(s) ({kinds}): QALIPSIS 0.18.f has no WebSocket or "
            "SSE step, support is coming soon."
        )


def emit(graph: dict) -> None:
    json.dump(graph, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
