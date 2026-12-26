#!/usr/bin/env python3
"""Turns one or more cURL commands into a declarative QALIPSIS scenario (YAML).

Users paste what the browser's "Copy as cURL" gave them, or the commands they already use to
exercise an API. Parsing them with the shell's own tokenizer avoids the guesswork of reading
quoted bodies by eye.

Usage:
    python3 curl_to_steps.py journey.curl [--scenario-name checkout] [--format yaml|json]
    pbpaste | python3 curl_to_steps.py -
"""

from __future__ import annotations

import argparse
import pathlib
import shlex
import sys
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from _scenario import (  # noqa: E402
    FORM_MIME, SSE_MIME, add_property, base_url, clean_headers, drop, emit, fail, http_version,
    new_graph, step_id, warn_unsupported_streaming,
)

# cURL options that carry a value we care about; anything else is either a flag or noise.
VALUE_OPTIONS = {
    "-X", "--request", "-H", "--header", "-d", "--data", "--data-raw", "--data-binary",
    "--data-ascii", "--data-urlencode", "-F", "--form", "-u", "--user", "-b", "--cookie",
    "-A", "--user-agent", "-e", "--referer", "--url", "-o", "--output", "--connect-timeout",
    "-m", "--max-time", "--retry", "--resolve", "--cacert", "--cert", "--key", "-w", "--write-out",
}
IGNORED_VALUE_OPTIONS = {
    "-A", "--user-agent", "-e", "--referer", "-o", "--output", "--connect-timeout", "-m",
    "--max-time", "--retry", "--resolve", "--cacert", "--cert", "--key", "-w", "--write-out",
}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Convert cURL commands into a declarative QALIPSIS scenario (YAML).")
    parser.add_argument("source", help="file holding the cURL commands, or - to read stdin")
    parser.add_argument("--scenario-name", help="kebab-case scenario name")
    parser.add_argument("--format", choices=("yaml", "json", "graph"), default="yaml",
                        help="format of the scenario (default: yaml); graph prints the parsed journey")
    parser.add_argument("--base-url-property", default="http.base-url", help="property holding the base URL")
    return parser.parse_args(argv)


def read_source(source: str) -> str:
    if source == "-":
        return sys.stdin.read()
    file = pathlib.Path(source)
    if not file.is_file():
        fail(f"File not found: {source}")
    return file.read_text(encoding="utf-8", errors="replace")


def split_commands(text: str) -> list[list[str]]:
    """Splits the input into one token list per cURL command, honouring line continuations."""
    joined = text.replace("\\\n", " ")
    commands = []
    for line in joined.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            tokens = shlex.split(stripped, comments=True)
        except ValueError as error:
            fail(f"Cannot parse this command, the quoting is unbalanced: {stripped}\n{error}")
        if not tokens:
            continue
        if tokens[0] == "curl":
            commands.append(tokens[1:])
        elif commands:
            commands[-1].extend(tokens)
        else:
            fail(f"This input holds no curl command: {stripped}")
    if not commands:
        fail("No curl command found in the input.")
    return commands


class CurlCommand:
    """One parsed cURL command, in the terms of the journey model."""

    def __init__(self, tokens: list[str]):
        self.url: str | None = None
        self.method: str | None = None
        self.headers: dict[str, str] = {}
        self.data: list[str] = []
        self.form_parts: dict[str, str] = {}
        self.urlencoded: list[str] = []
        self.user: str | None = None
        self.http2 = False
        self.get_with_data = False
        self._parse(tokens)

    def _parse(self, tokens: list[str]) -> None:
        index = 0
        while index < len(tokens):
            token = tokens[index]
            if token in ("--http2", "--http2-prior-knowledge"):
                self.http2 = True
            elif token in ("-G", "--get"):
                self.get_with_data = True
            elif token in VALUE_OPTIONS:
                value = tokens[index + 1] if index + 1 < len(tokens) else ""
                index += 1
                self._apply(token, value)
            elif token.startswith("-H") and len(token) > 2:
                self._apply("-H", token[2:])
            elif token.startswith("--"):
                pass  # valueless flags: --compressed, --location, --insecure, --silent, …
            elif token.startswith("-") and len(token) > 1:
                pass  # short flag clusters such as -sS
            elif self.url is None:
                self.url = token
            index += 1

    def _apply(self, option: str, value: str) -> None:
        if option in IGNORED_VALUE_OPTIONS:
            return
        if option in ("-X", "--request"):
            self.method = value.upper()
        elif option in ("-H", "--header"):
            name, separator, header_value = value.partition(":")
            if separator:
                self.headers[name.strip()] = header_value.strip()
        elif option in ("-d", "--data", "--data-raw", "--data-binary", "--data-ascii"):
            self.data.append(value)
        elif option == "--data-urlencode":
            self.urlencoded.append(value)
        elif option in ("-F", "--form"):
            name, separator, part = value.partition("=")
            if separator:
                self.form_parts[name] = part
        elif option in ("-u", "--user"):
            self.user = value
        elif option in ("-b", "--cookie"):
            pass  # captured cookies belong to the browser session, not to the load test
        elif option == "--url":
            self.url = value

    @property
    def content_type(self) -> str | None:
        for name, value in self.headers.items():
            if name.lower() == "content-type":
                return value
        return None

    @property
    def body(self) -> str:
        return "&".join(self.data) if self.data else ""

    def resolved_method(self) -> str:
        if self.method:
            return self.method
        if self.form_parts or self.data or self.urlencoded:
            return "GET" if self.get_with_data else "POST"
        return "GET"


def streaming_reason(command: CurlCommand) -> str | None:
    if urlsplit(command.url or "").scheme in ("ws", "wss"):
        return "websocket"
    accept = next((v for k, v in command.headers.items() if k.lower() == "accept"), "")
    if SSE_MIME in accept.lower():
        return "sse"
    return None


def build_request(command: CurlCommand, parts) -> dict:
    content_type = command.content_type
    mime = (content_type or "").split(";")[0].strip().lower()
    request: dict = {
        "method": command.resolved_method(),
        "path": parts.path or "/",
        "httpVersion": http_version("2" if command.http2 else "1.1"),
        "headers": clean_headers(command.headers),
        "parameters": dict(parse_qsl(parts.query, keep_blank_values=True)),
    }
    request["headers"].pop("cookie", None)

    if command.form_parts:
        request["kind"] = "multipart"
        request["fields"] = dict(command.form_parts)
    elif command.urlencoded or mime == FORM_MIME:
        request["kind"] = "form"
        pairs = command.urlencoded or [command.body]
        fields: dict[str, str] = {}
        for pair in pairs:
            for key, value in parse_qsl(pair, keep_blank_values=True):
                fields[key] = value
        request["fields"] = fields
        request["headers"].pop("content-type", None)
    else:
        request["kind"] = "simple"
        if command.body:
            request["body"] = command.body
            if mime:
                request["contentType"] = mime
                request["headers"].pop("content-type", None)
    if command.user:
        request["basicAuth"] = True
        request["headers"].pop("authorization", None)
    return request


def build_graph(args) -> dict:
    commands = [CurlCommand(tokens) for tokens in split_commands(read_source(args.source))]
    name = args.scenario_name or (pathlib.Path(args.source).stem if args.source != "-" else "curl-journey")
    graph = new_graph(name, description="Journey derived from cURL commands")
    taken_ids: set[str] = set()
    detected_base: str | None = None

    for command in commands:
        if not command.url:
            fail("A curl command has no URL.")
        reason = streaming_reason(command)
        if reason:
            drop(graph, command.url, reason)
            continue
        parts = urlsplit(command.url)
        if parts.scheme not in ("http", "https"):
            drop(graph, command.url, "unsupported-scheme", detail=f"scheme '{parts.scheme or 'none'}'")
            continue
        detected_base = detected_base or base_url(command.url)
        request = build_request(command, parts)
        if command.user:
            username, _, password = command.user.partition(":")
            add_property(graph, "http.username", default=username, description="Basic auth user")
            add_property(graph, "http.password", secret=True, description="Basic auth password")
            if password:
                graph["warnings"].append(
                    "A password was present in a curl command; it was replaced by the required, "
                    "defaultless property http.password."
                )
        graph["steps"].append({
            "id": step_id(request["method"], request["path"], taken_ids),
            "source": {"type": "curl", "order": len(graph["steps"])},
            "request": request,
            "connectionOverride": None,
            "verify": [],
            "optOut": None,
        })

    if not graph["steps"]:
        fail("None of the curl commands is an HTTP call QALIPSIS can replay.")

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
