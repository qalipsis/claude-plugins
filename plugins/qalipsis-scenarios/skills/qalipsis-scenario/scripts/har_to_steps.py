#!/usr/bin/env python3
"""Turns a HAR capture into a declarative QALIPSIS scenario (YAML).

Browsers capture everything: assets, analytics, retries, streaming. A load test wants the API
calls that carry the journey, once each, with the values that flow between them. This script
makes those decisions deterministically so the conversation can be about the journey instead of
about parsing.

Usage:
    python3 har_to_steps.py capture.har [--host api.example.com] [--scenario-name checkout]
                            [--format yaml|json] [--keep-assets]
                            [--base-url-property http.base-url]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from collections import Counter
from urllib.parse import urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from _scenario import (  # noqa: E402
    SSE_MIME, add_property, base_url, clean_headers, drop, emit, fail, http_version, is_static,
    new_graph, request_kind, step_id, warn_unsupported_streaming,
)

MIN_CORRELATED_VALUE_LENGTH = 8
# Keys that look like a correlated value even when they are short.
CORRELATION_KEY_HINTS = ("token", "id", "key", "session", "secret", "code", "nonce", "etag")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Convert a HAR capture into a declarative QALIPSIS scenario (YAML).")
    parser.add_argument("har", help="path to the .har file")
    parser.add_argument("--host", help="only keep requests to this host (default: the busiest API host)")
    parser.add_argument("--scenario-name", help="kebab-case scenario name (default: derived from the file name)")
    parser.add_argument("--format", choices=("yaml", "json", "graph"), default="yaml",
                        help="format of the scenario (default: yaml); graph prints the parsed journey")
    parser.add_argument("--base-url-property", default="http.base-url", help="property holding the base URL")
    parser.add_argument("--keep-assets", action="store_true", help="keep static assets instead of dropping them")
    return parser.parse_args(argv)


def load_entries(path: str) -> list[dict]:
    file = pathlib.Path(path)
    if not file.is_file():
        fail(f"HAR file not found: {path}")
    try:
        document = json.loads(file.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as error:
        fail(f"{path} is not valid JSON, so it is not a HAR file: {error}")
    entries = document.get("log", {}).get("entries") if isinstance(document, dict) else None
    if not isinstance(entries, list):
        fail(f"{path} has no log.entries array, so it is not a HAR file.")
    return entries


def streaming_reason(entry: dict, url: str, mime: str) -> str | None:
    if urlsplit(url).scheme in ("ws", "wss") or entry.get("_webSocketMessages") or entry.get("_resourceType") == "websocket":
        return "websocket"
    if mime.split(";")[0].strip().lower() == SSE_MIME:
        return "sse"
    return None


def busiest_api_host(entries: list[dict]) -> str | None:
    """Picks the host of the API calls, which is rarely the host serving the page's assets."""
    hosts = Counter()
    for entry in entries:
        request = entry.get("request", {})
        url = request.get("url", "")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            continue
        mime = entry.get("response", {}).get("content", {}).get("mimeType", "")
        if is_static(parts.path, mime):
            continue
        hosts[parts.netloc] += 1
    if not hosts:
        return None
    return hosts.most_common(1)[0][0].split(":")[0]


def header_map(headers: list[dict]) -> dict[str, str]:
    return {h.get("name", ""): h.get("value", "") for h in headers if h.get("name")}


def json_leaves(value, prefix="$"):
    """Yields (json-path, string value) for every string leaf of a parsed JSON document."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield from json_leaves(child, f"{prefix}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from json_leaves(child, f"{prefix}[{index}]")
    elif isinstance(value, str):
        yield prefix, value


def correlation_candidates(body: str) -> list[tuple[str, str, str]]:
    """Returns (name, json-path, value) for the response values worth carrying to a later step."""
    try:
        parsed = json.loads(body)
    except (json.JSONDecodeError, TypeError):
        return []
    candidates = []
    for path, value in json_leaves(parsed):
        name = path.rsplit(".", 1)[-1].split("[")[0]
        looks_like_key = any(hint in name.lower() for hint in CORRELATION_KEY_HINTS)
        if len(value) >= MIN_CORRELATED_VALUE_LENGTH or (looks_like_key and len(value) >= 4):
            candidates.append((name, path, value))
    return candidates


def substitute(text: str, value: str, name: str) -> str:
    return text.replace(value, "{" + name + "}")


def correlate(steps: list[dict]) -> None:
    """Links response values to the later requests that use them, as extract + placeholder."""
    for index, producer in enumerate(steps):
        body = producer.pop("_responseBody", "") or ""
        for name, path, value in correlation_candidates(body):
            used_by = []
            for consumer in steps[index + 1:]:
                request = consumer["request"]
                places = [
                    *(("header", key) for key, header in request.get("headers", {}).items() if value in header),
                    *(("parameter", key) for key, param in request.get("parameters", {}).items() if value in param),
                    *(("field", key) for key, field in request.get("fields", {}).items() if value in field),
                ]
                if value in (request.get("body") or ""):
                    places.append(("body", ""))
                if value in request.get("path", ""):
                    places.append(("path", ""))
                if places:
                    used_by.append((consumer, places))
            if not used_by:
                continue
            producer.setdefault("extract", [])
            if not any(e["path"] == path for e in producer["extract"]):
                producer["extract"].append({"name": name, "from": "body", "path": path})
            for consumer, places in used_by:
                request = consumer["request"]
                for where, key in places:
                    if where == "header":
                        request["headers"][key] = substitute(request["headers"][key], value, name)
                    elif where == "parameter":
                        request["parameters"][key] = substitute(request["parameters"][key], value, name)
                    elif where == "field":
                        request["fields"][key] = substitute(request["fields"][key], value, name)
                    elif where == "body":
                        request["body"] = substitute(request["body"], value, name)
                    elif where == "path":
                        request["path"] = substitute(request["path"], value, name)


def build_graph(args) -> dict:
    entries = load_entries(args.har)
    name = args.scenario_name or pathlib.Path(args.har).stem
    graph = new_graph(name, description=f"Journey derived from {pathlib.Path(args.har).name}")
    host = args.host or busiest_api_host(entries)
    if not host:
        fail("No HTTP or HTTPS request found in the capture.")

    seen: set[tuple] = set()
    taken_ids: set[str] = set()
    detected_base: str | None = None

    for entry in entries:
        request = entry.get("request", {})
        response = entry.get("response", {})
        url = request.get("url", "")
        parts = urlsplit(url)
        mime = response.get("content", {}).get("mimeType", "") or ""

        reason = streaming_reason(entry, url, mime)
        if reason:
            drop(graph, url, reason)
            continue
        if parts.scheme not in ("http", "https"):
            drop(graph, url, "unsupported-scheme", detail=f"scheme '{parts.scheme or 'none'}' is not an HTTP call")
            continue
        if parts.hostname != host:
            drop(graph, url, "other-host", detail=f"host {parts.hostname} is not the system under test")
            continue
        if not args.keep_assets and is_static(parts.path, mime):
            drop(graph, url, "static-asset", detail=mime or "matched by extension")
            continue

        post = request.get("postData") or {}
        body = post.get("text") or ""
        content_type = post.get("mimeType")
        signature = (request.get("method", "GET"), parts.path, parts.query, body)
        if signature in seen:
            drop(graph, url, "duplicate", detail="already captured with the same body")
            continue
        seen.add(signature)

        status = int(response.get("status") or 0)
        if status in (301, 302, 303, 307, 308):
            drop(graph, url, "redirect", detail=f"status {status}")
            continue

        detected_base = detected_base or base_url(url)
        headers = clean_headers(header_map(request.get("headers", [])))
        headers.pop("cookie", None)
        kind = request_kind(content_type)
        http_request: dict = {
            "kind": kind,
            "method": request.get("method", "GET").upper(),
            "path": parts.path or "/",
            "httpVersion": http_version(request.get("httpVersion") or response.get("httpVersion")),
            "headers": headers,
            "parameters": {},
        }
        for pair in request.get("queryString") or []:
            if pair.get("name"):
                http_request["parameters"][pair["name"]] = pair.get("value", "")
        if not http_request["parameters"] and parts.query:
            for chunk in parts.query.split("&"):
                key, _, value = chunk.partition("=")
                if key:
                    http_request["parameters"][key] = value
        if kind == "form":
            http_request["fields"] = {
                p.get("name"): p.get("value", "") for p in post.get("params", []) if p.get("name")
            }
        elif body:
            http_request["body"] = body
            if content_type:
                http_request["contentType"] = content_type.split(";")[0].strip()

        step = {
            "id": step_id(http_request["method"], http_request["path"], taken_ids),
            "source": {"type": "har", "order": len(graph["steps"])},
            "request": http_request,
            "connectionOverride": None,
            "verify": [{"kind": "status", "equals": status}] if status else [],
            "optOut": None,
            "_responseBody": response.get("content", {}).get("text") or "",
        }
        graph["steps"].append(step)

    if not graph["steps"]:
        fail(f"No API call to {host} survived filtering; use --host or --keep-assets to widen the selection.")

    correlate(graph["steps"])
    placeholder = add_property(
        graph, args.base_url_property, default=detected_base,
        description="Base URL of the system under test",
    )
    graph["scenario"]["connection"] = {
        "url": placeholder,
        "version": graph["steps"][0]["request"]["httpVersion"],
        "keepConnectionAlive": True,
    }
    warn_unsupported_streaming(graph)
    return graph


def main(argv=None) -> None:
    args = parse_args(argv)
    emit(build_graph(args), args.format)


if __name__ == "__main__":
    main()
