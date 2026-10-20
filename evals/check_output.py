#!/usr/bin/env python3
"""Static checks on a generated scenario and its qalipsis.yml.

These are the acceptance criteria of the specification turned into something a machine can
answer, so a regression in the skill shows up as a failing check rather than as a scenario a
user discovers is wrong. They are intentionally textual: they run without a JVM, in CI and in
the eval loop, next to (not instead of) the compilation in scripts/validate.sh.

Usage:
    python3 check_output.py MyScenario.kt [--yml qalipsis.yml] [--json]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

# Assertion libraries that are not Kotest and must not appear in a generated scenario.
FOREIGN_ASSERTIONS = ("assertk", "org.junit.jupiter.api.Assertions", "org.assertj", "kotlin.test.assert")
CONNECTION_SETTING = re.compile(r"\b(url\(|address\(|bootstrap\(|connection\s*\{|connect\s*\{)")
STEP_BLOCK = re.compile(r"\.(httpApache|netty|kafka|sql|cassandra|mongodb|elasticsearch|influxdb|graphite|"
                        r"redisLettuce|rabbitmq|jms|jakarta|r2dbcJasync)\(\)\s*\n?\s*\.(\w+)\s*(\{|\()")
PROPERTY = re.compile(r'@Property\(\s*name\s*=\s*"([^"]+)"')
HARD_CODED_URL = re.compile(r'"(https?://(?!localhost|127\.0\.0\.1)[^"]+)"')
# The @Property default is where an endpoint belongs; the annotation's arguments may span lines.
PROPERTY_ANNOTATION = re.compile(r"@Property\s*\(")
# Identifiers of XML vocabularies (SOAP envelope, XML parser features) are never dialled.
XML_IDENTIFIER_HOSTS = ("schemas.xmlsoap.org", "www.w3.org", "apache.org/xml", "xml.org/sax", "schemas.microsoft.com", "docs.oasis-open.org", "tempuri.org")
STAGE_PERCENTAGE = re.compile(r"stage\(\s*(?:minionsPercentage\s*=\s*)?([0-9]+(?:\.[0-9]+)?)")

# DSL namespace -> the package whose `configuration.defaults` extension it needs.
PLUGIN_PACKAGES = {
    "httpApache": "http",
    "netty": "netty",
    "kafka": "kafka",
    "sql": "sql",
    "cassandra": "cassandra",
    "mongodb": "mongodb",
    "elasticsearch": "elasticsearch",
    "influxdb": "influxdb",
    "graphite": "graphite",
    "redisLettuce": "redis.lettuce",
    "rabbitmq": "rabbitmq",
    "jms": "jms",
    "jakarta": "jakarta",
    "r2dbcJasync": "r2dbc.jasync",
}


class Report:
    def __init__(self):
        self.checks: dict[str, dict] = {}

    def add(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks[name] = {"passed": passed, "detail": detail}

    @property
    def passed(self) -> bool:
        return all(check["passed"] for check in self.checks.values())

    def as_dict(self) -> dict:
        return {"passed": self.passed, "checks": self.checks}


def strip_comments(code: str) -> str:
    """Removes comments without eating URLs: the // of https:// is preceded by a colon."""
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)
    return re.sub(r"(?<!:)//[^\n]*", "", code)


def balanced_block(code: str, open_brace: int) -> str:
    """Returns the text between a `{` and its matching `}`."""
    depth, index = 1, open_brace + 1
    while index < len(code) and depth:
        depth += {"{": 1, "}": -1}.get(code[index], 0)
        index += 1
    return code[open_brace + 1:index - 1]


def without_property_annotations(code: str) -> str:
    """The code without the arguments of `@Property(...)`, whose `orElse` default may be a URL."""
    parts, cursor = [], 0
    for match in PROPERTY_ANNOTATION.finditer(code):
        if match.start() < cursor:
            continue
        depth, index = 1, match.end()
        while index < len(code) and depth:
            depth += {"(": 1, ")": -1}.get(code[index], 0)
            index += 1
        parts.append(code[cursor:match.start()])
        cursor = index
    return "".join(parts) + code[cursor:]


def scenario_body(code: str) -> str:
    """Everything after `.start()`: the steps, as opposed to the scenario configuration."""
    _, separator, body = code.partition(".start()")
    return body if separator else code


def defaults_blocks(code: str) -> list[str]:
    """The texts of the scenario-level defaults blocks, where connection settings belong."""
    blocks = []
    for match in re.finditer(r"\(\)\.defaults\s*\{", code):
        blocks.append(balanced_block(code, match.end() - 1))
    return blocks


def without_defaults(code: str, blocks: list[str]) -> str:
    """The code with each defaults block removed, so only the steps remain."""
    for block in blocks:
        code = code.replace(block, "")
    return code


def check_scenario(code: str, report: Report) -> None:
    clean = strip_comments(code)
    body = scenario_body(clean)
    defaults_list = defaults_blocks(clean)
    defaults = "\n".join(defaults_list)
    steps_only = without_defaults(clean, defaults_list)

    uses_http = "httpApache()" in clean or "netty().http" in clean or ".http {" in clean
    report.add(
        "apache-http-plugin",
        not re.search(r"netty\(\)\s*\n?\s*\.http", clean),
        "HTTP steps must use httpApache(), not the legacy Netty HTTP step.",
    )
    if uses_http and "httpApache()" in clean:
        warmup = "ConnectionStrategyType.WARMUP" in defaults and re.search(r"shared\s*=\s*false", defaults)
        report.add(
            "explicit-warmup-strategy",
            bool(warmup),
            "The HTTP defaults must set ConnectionStrategyType.WARMUP with shared = false.",
        )

    redundant = [
        line.strip() for line in steps_only.splitlines()
        if re.search(r"monitoring\s*\{\s*(all\(\)|events\s*=\s*true|meters\s*=\s*true)", line)
        or re.search(r"report\s*\{\s*reportErrors\s*=\s*true", line)
    ]
    report.add(
        "no-redundant-monitoring",
        not redundant,
        "Monitoring and error reporting are on by default; only opt-outs belong in the code: "
        + "; ".join(redundant),
    )

    uncommented = []
    cursor = 0
    for match in re.finditer(r"(monitoring|report)\s*\{[^}]*=\s*false", clean):
        # `clean` has lost its comments, so its offsets mean nothing in `code`: find the opt-out there.
        position = code.find(match.group(0), cursor)
        cursor = max(cursor, position + 1)
        preceding = code[:position].splitlines()[-3:]
        if not any("//" in line for line in preceding):
            uncommented.append(match.group(0).splitlines()[0])
    report.add(
        "opt-outs-are-commented",
        not uncommented,
        "Each monitoring or report opt-out needs a comment saying why: " + "; ".join(uncommented),
    )

    # A step may override a connection setting when it genuinely differs — an auth server on
    # another host, say. What must not happen is a step repeating the default verbatim.
    default_settings = set(re.findall(r"\b(?:url|address|bootstrap)\s*\([^)]*\)", defaults))
    duplicated = []
    for line in steps_only.splitlines():
        if not CONNECTION_SETTING.search(line) or "defaults" in line:
            continue
        settings = re.findall(r"\b(?:url|address|bootstrap)\s*\([^)]*\)", line)
        if any(setting in default_settings for setting in settings) or not settings:
            duplicated.append(line.strip())
    report.add(
        "connection-declared-once",
        not duplicated,
        "These step-level connection settings repeat the plugin defaults: " + "; ".join(duplicated),
    )

    foreign = [library for library in FOREIGN_ASSERTIONS if library in clean]
    report.add(
        "kotest-assertions-only",
        not foreign,
        "Assertions must use Kotest, found: " + ", ".join(foreign),
    )

    percentages = [float(value) for value in STAGE_PERCENTAGE.findall(clean)]
    if percentages:
        total = round(sum(percentages), 6)
        report.add(
            "stage-percentages-sum-to-100",
            total == 100.0,
            f"The stage percentages sum to {total}, QALIPSIS requires exactly 100.0.",
        )

    hard_coded = [
        url for url in HARD_CODED_URL.findall(without_property_annotations(clean))
        if "example.com/docs" not in url and not any(host in url for host in XML_IDENTIFIER_HOSTS)
    ]
    report.add(
        "no-hard-coded-endpoints",
        not hard_coded,
        "Endpoints must come from @Property, found: " + ", ".join(hard_coded),
    )

    unnamed = []
    for match in STEP_BLOCK.finditer(clean):
        if match.group(2) in ("defaults", "closeTcp", "closeHttp"):
            continue
        if match.group(3) != "{":
            continue
        block = balanced_block(clean, match.end() - 1)
        # A step is named inside its own block, or by the .configure {} that directly follows it.
        following = clean[match.end() + len(block):match.end() + len(block) + 160].lstrip("}").lstrip()
        # Only a .configure {} chained directly onto the step names that step.
        configure = following.partition("{")[2].partition("}")[0] if following.startswith(".configure") else ""
        if not re.search(r'name\s*=\s*"[a-z0-9]+(-[a-z0-9]+)*"', block + configure):
            unnamed.append(match.group(2))
    report.add(
        "every-step-named",
        not unnamed,
        "Every step needs an explicit kebab-case name, missing on: " + ", ".join(unnamed),
    )

    # Kotlin cannot infer a plugin's `defaults` extension: each one needs its own
    # `<plugin>.configuration.defaults` import. A missing one is the most frequent
    # compilation failure, and it is invisible until the compiler runs.
    missing_imports = []
    for namespace in {match.group(1) for match in re.finditer(r"\b(\w+)\(\)\.defaults\s*\{", clean)}:
        if not re.search(rf"^import io\.qalipsis\.plugins\.[\w.]*configuration\.defaults", clean, re.MULTILINE):
            missing_imports.append(namespace)
            continue
        package = PLUGIN_PACKAGES.get(namespace)
        if package and f"import io.qalipsis.plugins.{package}.configuration.defaults" not in clean:
            missing_imports.append(namespace)
    report.add(
        "defaults-imports-present",
        not missing_imports,
        "These defaults blocks have no matching configuration.defaults import: "
        + ", ".join(sorted(missing_imports)),
    )

    names = re.findall(r'name\s*=\s*"([^"]+)"', body)
    duplicates = {name for name in names if names.count(name) > 1}
    report.add("step-names-unique", not duplicates, "Duplicated step names: " + ", ".join(sorted(duplicates)))


def flatten_yml(text: str) -> set[str]:
    """Collects the dotted keys of a simple YAML document, without requiring PyYAML."""
    keys: set[str] = set()
    stack: list[tuple[int, str]] = []
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#") or raw.strip().startswith("-"):
            continue
        indent = len(raw) - len(raw.lstrip())
        name, separator, value = raw.strip().partition(":")
        if not separator:
            continue
        while stack and stack[-1][0] >= indent:
            stack.pop()
        path = ".".join([parent for _, parent in stack] + [name.strip()])
        keys.add(path)
        if not value.strip():
            stack.append((indent, name.strip()))
    return keys


SECRET_WORDS = ("password", "secret", "token", "api-key")
# `oauth.token-url` names where to fetch a token, `orders.api-key-header` the header that carries it: neither is the secret.
NOT_SECRET_SUFFIXES = ("-url", "-uri", "-endpoint", "-path", "-host", "-type", "-ttl", "-expiry", "-header", "-header-name")


def is_secret_key(key: str) -> bool:
    name = key.strip().rsplit(".", 1)[-1]
    return any(word in name for word in SECRET_WORDS) and not name.endswith(NOT_SECRET_SUFFIXES)


def check_yml(code: str, yml_text: str, report: Report) -> None:
    keys = flatten_yml(yml_text)
    declared = set(PROPERTY.findall(code))
    missing = sorted(key for key in declared if key not in keys)
    report.add(
        "properties-match-yml",
        not missing,
        "Properties declared in the scenario but absent from qalipsis.yml: " + ", ".join(missing),
    )

    for family in ("events", "meters"):
        enabled = f"{family}.export.enabled" in keys
        targets = [
            key for key in keys
            if key.startswith(f"{family}.export.") and key.count(".") == 3 and key.endswith(".enabled")
        ]
        if enabled and not targets:
            report.add(
                "no-export-without-target", False,
                f"{family}.export.enabled is set but no target is configured.",
            )
            break
    else:
        report.add("no-export-without-target", True)

    live = "report.export.console-live.enabled" in keys
    report.add(
        "console-live-explicit",
        live,
        "report.export.console-live.enabled must be set explicitly, because QALIPSIS enables it "
        "by default in standalone mode and it fails in headless CI.",
    )

    report.add(
        "report-publisher-configured",
        any(key.startswith("report.export.") for key in keys),
        "qalipsis.yml configures no report publisher.",
    )

    secrets = [key for key in keys if is_secret_key(key)]
    inlined = []
    for line in yml_text.splitlines():
        if line.lstrip().startswith("#"):
            continue  # a comment that mentions "secrets" and contains a colon is not a key
        name, separator, value = line.strip().partition(":")
        if separator and value.strip() and not value.strip().startswith("${"):
            if is_secret_key(name):
                inlined.append(name.strip())
    report.add(
        "secrets-are-placeholders",
        not inlined,
        "Secrets must be ${ENV_VAR} placeholders, found values for: " + ", ".join(inlined),
    )
    if secrets and not inlined:
        report.checks["secrets-are-placeholders"]["detail"] = "All secret keys use placeholders."


def check_expectations(clean: str, expected: list[str], forbidden: list[str], report: Report) -> None:
    """Per-eval assertions declared in evals.json that no generic rule can know (e.g. the documented status)."""
    for wanted, specs in ((True, expected), (False, forbidden)):
        for spec in specs:
            name, _, regex = spec.partition("=")
            found = re.search(regex, clean)
            report.add(
                name, bool(found) == wanted,
                f"The scenario {'must' if wanted else 'must not'} match /{regex}/.",
            )


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Run the acceptance checks on a generated scenario.")
    parser.add_argument("scenario", help="generated .kt file")
    parser.add_argument("--yml", help="generated qalipsis.yml")
    parser.add_argument("--expect", action="append", default=[], metavar="NAME=REGEX",
                        help="the scenario must match REGEX (repeatable); reported as check NAME")
    parser.add_argument("--forbid", action="append", default=[], metavar="NAME=REGEX",
                        help="the scenario must not match REGEX (repeatable); reported as check NAME")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = parser.parse_args(argv)

    scenario_path = pathlib.Path(args.scenario)
    if not scenario_path.is_file():
        print(f"Scenario file not found: {args.scenario}", file=sys.stderr)
        raise SystemExit(2)
    code = scenario_path.read_text(encoding="utf-8", errors="replace")

    report = Report()
    check_scenario(code, report)
    check_expectations(strip_comments(code), args.expect, args.forbid, report)
    if args.yml:
        yml_path = pathlib.Path(args.yml)
        if not yml_path.is_file():
            print(f"qalipsis.yml not found: {args.yml}", file=sys.stderr)
            raise SystemExit(2)
        check_yml(code, yml_path.read_text(encoding="utf-8", errors="replace"), report)

    if args.json:
        json.dump(report.as_dict(), sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        for name, result in report.checks.items():
            mark = "PASS" if result["passed"] else "FAIL"
            print(f"[{mark}] {name}" + (f" — {result['detail']}" if not result["passed"] else ""))
        print(f"\n{'ALL CHECKS PASSED' if report.passed else 'SOME CHECKS FAILED'}")
    raise SystemExit(0 if report.passed else 1)


if __name__ == "__main__":
    main()
