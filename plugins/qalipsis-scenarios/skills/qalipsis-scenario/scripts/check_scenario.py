#!/usr/bin/env python3
"""Checks declarative QALIPSIS scenarios (YAML or JSON) without a JVM.

The JVM verification (`--validate`, run by validate.sh) is the reference, but it needs a JDK and
the QALIPSIS dependencies. This script catches most mistakes in a second, so the skill can fix a
scenario before paying for the JVM:

* the structure, the step types and their options, against references/scenario.schema.json;
* duplicate keys and duplicate step names;
* the syntax of the expressions: the {{ }} templates and the options that hold an expression;
* values that look like secrets written in clear.

Errors are printed as `file:line:column: message`, the format of `--validate`.

Usage:
    python3 check_scenario.py my-scenario.yaml [more.yaml …]
    python3 check_scenario.py --validation-properties my-scenario.yaml   # values for --validate
    python3 check_scenario.py --list-steps                                # the step types
    python3 check_scenario.py --describe netty.http                       # the options of a step

Exit codes: 0 valid, 1 invalid, 2 bad usage, 3 check unavailable (PyYAML or jsonschema missing).
"""

from __future__ import annotations

import argparse
import difflib
import json
import pathlib
import re
import sys
from urllib.parse import urlsplit, urlunsplit

SCHEMA_FILE = pathlib.Path(__file__).resolve().parent.parent / "references" / "scenario.schema.json"
SCENARIO_DEFINITION = "_scenario"
TOP_LEVEL_KEYS = ("qalipsis", "expressionLanguage", "scenario", "load", "background")
SPLIT_KEY = "split"
EXPRESSION_MARK = "Expression "
TEMPLATE = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
SECRET_NAMES = re.compile(r"(password|passwd|secret|token|api[-_]?key|authorization|credential)", re.IGNORECASE)
LOCALHOST = "localhost"
PLACEHOLDER_SECRET = "validation-secret"
PLACEHOLDERS_BY_TYPE = {"integer": "1", "decimal": "1.0", "boolean": "true", "duration": "1s", "string": "validation"}

try:
    import yaml
except ImportError:  # pragma: no cover - depends on the environment
    yaml = None


def unavailable(what: str) -> None:
    print(f"CHECK UNAVAILABLE: {what} is not installed (pip install pyyaml jsonschema).", file=sys.stderr)
    print("Run scripts/validate.sh for the JVM verification, or report the scenario as not checked.", file=sys.stderr)
    raise SystemExit(3)


# --------------------------------------------------------------------------------------------
# Loading, with the position of every value
# --------------------------------------------------------------------------------------------

class Document:
    """A scenario with the line and column (1-based) of each of its values, by path."""

    def __init__(self, file: str, value, positions: dict[tuple, tuple[int, int]]):
        self.file, self.value, self.positions = file, value, positions

    def where(self, path) -> str:
        path = tuple(path)
        while path and path not in self.positions:
            path = path[:-1]
        line, column = self.positions.get(path, (1, 1))
        return f"{self.file}:{line}:{column}"


def _convert(node, path: tuple, positions: dict, errors: list, file: str):
    """Builds the value of a node; the keys stay texts, as `on` in innerJoin, which YAML 1.1 reads as a boolean."""
    positions[path] = (node.start_mark.line + 1, node.start_mark.column + 1)
    if isinstance(node, yaml.MappingNode):
        result = {}
        for key_node, value_node in node.value:
            key = key_node.value
            if key in result:
                errors.append(f"{file}:{key_node.start_mark.line + 1}:{key_node.start_mark.column + 1}: "
                              f"The key '{key}' is set twice")
            result[key] = _convert(value_node, path + (key,), positions, errors, file)
        return result
    if isinstance(node, yaml.SequenceNode):
        return [_convert(child, path + (index,), positions, errors, file) for index, child in enumerate(node.value)]
    return yaml.constructor.SafeConstructor().construct_object(node)


def load_documents(file: str, errors: list) -> list[Document]:
    text = pathlib.Path(file).read_text(encoding="utf-8")
    if yaml is None:
        if not file.endswith(".json"):
            unavailable("PyYAML")
        return [Document(file, json.loads(text), {})]
    documents = []
    try:
        for node in yaml.compose_all(text, Loader=yaml.SafeLoader):
            if node is not None:
                positions: dict = {}
                documents.append(Document(file, _convert(node, (), positions, errors, file), positions))
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f"{file}:{mark.line + 1}:{mark.column + 1}" if mark else file
        errors.append(f"{where}: Invalid YAML: {getattr(error, 'problem', error)}")
    return documents


# --------------------------------------------------------------------------------------------
# Schema
# --------------------------------------------------------------------------------------------

class Schema:
    def __init__(self):
        self.root = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
        # The configuration of the scenario is validated on its own, as a definition among the others.
        self.defs = {**self.root["$defs"], SCENARIO_DEFINITION: self.root["properties"]["scenario"]}
        self.root_types = sorted(self.defs["rootStep"]["properties"])
        self.next_types = sorted(self.defs["nextStep"]["properties"])
        self._validators: dict = {}

    def validator(self, reference: str):
        if reference not in self._validators:
            try:
                import jsonschema
            except ImportError:
                unavailable("jsonschema")
            schema = {"$defs": self.defs, "$ref": reference}
            self._validators[reference] = jsonschema.Draft202012Validator(schema)
        return self._validators[reference]

    def options(self, step_type: str) -> dict:
        return self.defs.get(f"options.{step_type}", {})

    def expression_options(self, step_type: str) -> tuple[bool, set[str]]:
        """Whether the short form of a step is an expression, and which of its options are expressions."""
        options = self.options(step_type)
        whole, keys = False, set()
        for variant in options.get("anyOf", [options]):
            for key, spec in (variant.get("properties") or {}).items():
                if _mentions_expression(spec):
                    keys.add(key)
            if any(_mentions_expression(part) for part in variant.get("allOf", [])):
                whole = True
        return whole, keys


def _mentions_expression(schema) -> bool:
    """Whether a part of the schema, without following the references, describes an expression."""
    if isinstance(schema, dict):
        if EXPRESSION_MARK in (schema.get("description") or ""):
            return True
        return any(_mentions_expression(child) for key, child in schema.items() if key != "description")
    if isinstance(schema, list):
        return any(_mentions_expression(child) for child in schema)
    return False


def schema_errors(schema: Schema, document: Document, reference: str, value, path: tuple) -> list[str]:
    import jsonschema
    validator = schema.validator(reference)
    found = []
    for error in sorted(validator.iter_errors(value), key=lambda e: list(e.absolute_path)):
        best = jsonschema.exceptions.best_match([error])
        location = path + tuple(best.absolute_path)
        found.append(f"{document.where(location)}: {describe(best)}")
    return found


def describe(error) -> str:
    if error.validator == "additionalProperties":
        return error.message.replace("Additional properties are not allowed", "Unknown option")
    if error.validator in ("anyOf", "oneOf") and error.context:
        reasons = sorted({c.message for c in error.context})
        return "Invalid value: " + "; or ".join(reasons[:3])
    return error.message


# --------------------------------------------------------------------------------------------
# Expressions
# --------------------------------------------------------------------------------------------

def expression_problem(expression: str) -> str | None:
    """Lightweight syntax check of a CEL expression: delimiters, quotes, assignments, empty bodies."""
    if not expression.strip():
        return "The expression is empty"
    closing = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    index, quote = 0, None
    while index < len(expression):
        char = expression[index]
        if quote:
            if char == "\\":
                index += 1
            elif char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char in "([{":
            stack.append(char)
        elif char in closing:
            if not stack or stack.pop() != closing[char]:
                return f"Unbalanced '{char}' in the expression"
        elif char == "=" and expression[index - 1:index] not in ("=", "!", "<", ">") \
                and expression[index + 1:index + 2] != "=":
            return "A single '=' is an assignment, which CEL does not have: compare with '=='"
        index += 1
    if quote:
        return "A text is not closed in the expression"
    if stack:
        return f"Unclosed '{stack[-1]}' in the expression"
    if re.search(r"(&&|\|\||[+\-*/%<>!]=?|==)\s*$", expression.strip()):
        return "The expression ends with an operator"
    return None


def template_problems(text: str) -> list[str]:
    problems = []
    if text.count("{{") != text.count("}}"):
        problems.append("The text has unbalanced '{{' and '}}'")
    for body in TEMPLATE.findall(text):
        problem = expression_problem(body)
        if problem:
            problems.append(f"{problem}: {{{{{body}}}}}")
    return problems


def walk_values(value, path: tuple):
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk_values(child, path + (key,))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_values(child, path + (index,))


# --------------------------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------------------------

class Checker:
    def __init__(self, schema: Schema, document: Document, names: dict):
        self.schema, self.document, self.names = schema, document, names
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, path, message: str) -> None:
        self.errors.append(f"{self.document.where(path)}: {message}")

    def check(self) -> None:
        value = self.document.value
        if not isinstance(value, dict):
            self.error((), "A scenario is an object with the keys qalipsis, scenario and load")
            return
        for key in value:
            if key not in TOP_LEVEL_KEYS:
                self.error((key,), f"Unknown key '{key}', expected one of: {', '.join(TOP_LEVEL_KEYS)}")
        for key in ("qalipsis", "scenario", "load"):
            if key not in value:
                self.error((), f"The key '{key}' is required")
        if "qalipsis" in value and value["qalipsis"] != 1:
            self.error(("qalipsis",), "The version of the format is 1")
        if isinstance(value.get("scenario"), dict):
            self.errors += schema_errors(self.schema, self.document, f"#/$defs/{SCENARIO_DEFINITION}",
                                         value["scenario"], ("scenario",))
            self.check_templates(value["scenario"], ("scenario",))
        if "load" in value:
            self.check_chain(value["load"], ("load",), root=True)
        for index, item in enumerate(value.get("background") or []):
            self.check_chain(item, ("background", index), root=True)

    def check_chain(self, chain, path: tuple, root: bool) -> None:
        steps = chain if isinstance(chain, list) else [chain]
        for index, step in enumerate(steps):
            step_path = path + (index,) if isinstance(chain, list) else path
            self.check_step(step, step_path, root and index == 0)

    def check_step(self, step, path: tuple, first: bool) -> None:
        if not isinstance(step, dict):
            self.error(path, "A step is an object whose only key is its type, such as 'verify'")
            return
        types = [key for key in step if key != SPLIT_KEY]
        if len(types) != 1:
            self.error(path, f"A step has exactly one type, found: {', '.join(types) or 'none'}")
            return
        step_type = types[0]
        allowed = self.schema.root_types if first else self.schema.next_types
        if step_type not in allowed:
            known = self.schema.root_types if first else self.schema.next_types
            close = difflib.get_close_matches(step_type, known, n=3)
            where = "start a chain" if first else "follow another step"
            hint = f", did you mean {' or '.join(close)}?" if close else ""
            self.error(path + (step_type,), f"The step '{step_type}' does not exist or cannot {where}{hint}")
            return
        options = step[step_type]
        self.errors += schema_errors(self.schema, self.document, f"#/$defs/options.{step_type}", options,
                                     path + (step_type,))
        self.check_expressions(step_type, options, path + (step_type,))
        self.check_templates(options, path + (step_type,))
        self.check_name(options, path + (step_type,))
        if SPLIT_KEY in step:
            for index, branch in enumerate(step[SPLIT_KEY] or []):
                self.check_chain(branch, path + (SPLIT_KEY, index), root=False)

    def check_expressions(self, step_type: str, options, path: tuple) -> None:
        whole, keys = self.schema.expression_options(step_type)
        candidates = []
        if whole and isinstance(options, str):
            candidates.append((path, options))
        if whole and isinstance(options, list):
            candidates += [(path + (i,), item) for i, item in enumerate(options) if isinstance(item, str)]
        if isinstance(options, dict):
            for key in keys:
                value = options.get(key)
                if isinstance(value, str):
                    candidates.append((path + (key,), value))
                elif isinstance(value, list):
                    for index, item in enumerate(value):
                        text = item.get("expression") if isinstance(item, dict) else item
                        if isinstance(text, str):
                            candidates.append((path + (key, index), text))
                elif isinstance(value, dict) and isinstance(value.get("expression"), str):
                    candidates.append((path + (key, "expression"), value["expression"]))
        for where, text in candidates:
            if "{{" in text:
                self.error(where, "This option is an expression already: write it without {{ }}")
                continue
            problem = expression_problem(text)
            if problem:
                self.error(where, problem)

    def check_templates(self, value, path: tuple) -> None:
        for where, item in walk_values(value, path):
            if isinstance(item, str) and ("{{" in item or "}}" in item):
                for problem in template_problems(item):
                    self.error(where, problem)
            if isinstance(item, str) and where and isinstance(where[-1], str) \
                    and SECRET_NAMES.search(where[-1]) and item and "{{" not in item \
                    and where[-1] not in ("secret",):
                self.warnings.append(f"{self.document.where(where)}: '{where[-1]}' looks like a secret written "
                                     "in clear: use {{ secret('…') }} and declare it in scenario.configuration")

    def check_name(self, options, path: tuple) -> None:
        name = options.get("name") if isinstance(options, dict) else None
        if not isinstance(name, str):
            return
        if name in self.names:
            self.error(path + ("name",), f"The step name '{name}' is already used at {self.names[name]}")
        else:
            self.names[name] = self.document.where(path + ("name",))


# --------------------------------------------------------------------------------------------
# Values for the JVM verification
# --------------------------------------------------------------------------------------------

def local_value(value: str) -> str:
    """Points a URL or a host at localhost: --validate resolves the host names of the connections."""
    parts = urlsplit(value)
    if parts.scheme and parts.hostname:
        netloc = LOCALHOST + (f":{parts.port}" if parts.port else "")
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    return value


def validation_properties(documents: list[Document]) -> list[str]:
    lines = []
    for document in documents:
        scenario = document.value.get("scenario") if isinstance(document.value, dict) else None
        configuration = (scenario or {}).get("configuration") or {}
        for key, declaration in configuration.items():
            declaration = declaration if isinstance(declaration, dict) else {"default": declaration}
            if declaration.get("secret") is True:
                lines.append(f"qalipsis.secrets.{key}={PLACEHOLDER_SECRET}")
            elif "default" not in declaration:
                lines.append(f"{key}={PLACEHOLDERS_BY_TYPE.get(declaration.get('type', 'string'), 'validation')}")
            elif isinstance(declaration["default"], str):
                if key.endswith((".host", ".hostname")):
                    lines.append(f"{key}={LOCALHOST}")
                elif local_value(declaration["default"]) != declaration["default"]:
                    lines.append(f"{key}={local_value(declaration['default'])}")
    return lines


# --------------------------------------------------------------------------------------------
# Description of the steps
# --------------------------------------------------------------------------------------------

def describe_step(schema: Schema, step_type: str) -> None:
    options = schema.options(step_type)
    if not options:
        close = difflib.get_close_matches(step_type, schema.next_types + schema.root_types, n=5)
        print(f"Unknown step type '{step_type}'." + (f" Closest: {', '.join(close)}" if close else ""), file=sys.stderr)
        raise SystemExit(2)
    print(f"{step_type}{' (can start a chain)' if step_type in schema.root_types else ''}")
    for variant in options.get("anyOf", [options]):
        if variant.get("type") == "object":
            required = set(variant.get("required") or [])
            for key, spec in variant.get("properties", {}).items():
                text = spec.get("description") or schema.defs.get(spec.get("$ref", "#").split("/")[-1], {}).get("description", "")
                print(f"  {key}{' (required)' if key in required else ''}: {text}")
        for part in variant.get("allOf", []):
            if part.get("description"):
                print(f"  short form: {part['description']}")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Check declarative QALIPSIS scenarios without a JVM.")
    parser.add_argument("files", nargs="*", help="YAML or JSON scenario files")
    parser.add_argument("--validation-properties", action="store_true",
                        help="print the configuration to verify the files with --validate (key=value lines)")
    parser.add_argument("--list-steps", action="store_true", help="list the step types")
    parser.add_argument("--describe", metavar="TYPE", help="describe the options of a step type")
    args = parser.parse_args(argv)
    schema = Schema()

    if args.list_steps:
        for step_type in sorted(set(schema.next_types) | set(schema.root_types)):
            if step_type not in schema.next_types:
                print(step_type + " (only starts a chain)")
            else:
                print(step_type + (" (can start a chain)" if step_type in schema.root_types else ""))
        return
    if args.describe:
        describe_step(schema, args.describe)
        return
    if not args.files:
        parser.error("give at least one scenario file")

    errors: list[str] = []
    warnings: list[str] = []
    documents: list[Document] = []
    for file in args.files:
        if not pathlib.Path(file).is_file():
            print(f"File not found: {file}", file=sys.stderr)
            raise SystemExit(2)
        documents += load_documents(file, errors)

    if args.validation_properties:
        print("\n".join(validation_properties(documents)))
        return

    for document in documents:
        checker = Checker(schema, document, {})
        checker.check()
        errors += checker.errors
        warnings += checker.warnings
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if errors:
        print("CHECK FAILED:", file=sys.stderr)
        for error in errors:
            print(error, file=sys.stderr)
        raise SystemExit(1)
    print(f"CHECK OK — {len(documents)} scenario(s) match the schema of the declarative scenarios.")


if __name__ == "__main__":
    main()
