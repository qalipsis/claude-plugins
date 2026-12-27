#!/usr/bin/env python3
"""Conversation-level checks on an eval transcript.

Some acceptance criteria are about what the skill asks, not about what it generates: the HTTP
reuse question it must not ask, the TCP question it must always ask, the single monitoring
opt-out question, the confirmed property defaults, and consent before a web search. Those live
in the transcript, so they are checked here.

Usage:
    python3 check_transcript.py transcript.txt [--uses-tcp] [--scenario scenario.yaml] [--json]
    cat transcript.txt | python3 check_transcript.py - --uses-tcp
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

QUESTION = re.compile(r"[^.?!\n]*\?")
HTTP_REUSE = re.compile(r"\bhttp.*\b(reuse|re-use|keep[- ]alive|connection strategy|same connection)\b")
TCP_REUSE = re.compile(r"\b(reuse|re-use|same connection|opened by|earlier step|previous step)\b")
OPT_OUT = re.compile(r"\b(disable|opt(ting)? out|(turn|switch)(ed|ing)?\b[\w\s,]{0,60}\boff)\b")
MONITORED = re.compile(r"\b(monitoring|events?|meters?|error reporting)\b")
PROPERTY_DEFAULT_PROPOSAL = re.compile(
    r"\b(propert(y|ies)|defaults?)\b[^.?!]*\b(propose|suggest|confirm|change)\b", re.IGNORECASE
)
CONFIRMATION = re.compile(r"\b(confirmed|yes|looks good|go ahead|that's right|fine|ok|okay)\b", re.IGNORECASE)
# Only a tool call counts: a consent question that merely names the researcher agent is not a search.
WEB_SEARCH = re.compile(r"\[tool:\s*(WebSearch|WebFetch|(?:Task|Agent)\b[^\]]*protocol-researcher)[^\]]*\]")
CONSENT_REQUEST = re.compile(
    r"\b(may I|can I|shall I|should I|do you want me to|is it ok|do you consent|do you agree|would you like me to"
    r"|permission|your consent|ok if I)\b[^?]*\b(search|look .* up|research)\b[^?]*\?",
    re.IGNORECASE,
)
PROPERTY_ANNOTATION = re.compile(r"@ScenarioParameter\s*\(([^)]*)\)")
PROPERTY_DEFAULT = re.compile(r'defaultValue\s*=\s*"([^"]*)"')
# The default of a property in scenario.configuration of a declarative scenario, on one line.
CONFIGURATION_DEFAULT = re.compile(r'^\s+[\w.-]+:\s*\{[^}\n]*\bdefault:\s*"?([^",}\n]+?)"?\s*[,}]', re.MULTILINE)
ASSISTANT_TURN = re.compile(r"^\s*(Assistant|assistant)\s*:", re.MULTILINE)


class Report:
    def __init__(self):
        self.checks: dict[str, dict] = {}
        self.metrics: dict[str, int] = {}

    def add(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks[name] = {"passed": passed, "detail": detail}

    @property
    def passed(self) -> bool:
        return all(check["passed"] for check in self.checks.values())

    def as_dict(self) -> dict:
        return {"passed": self.passed, "checks": self.checks, "metrics": self.metrics}


def assistant_turns(transcript: str) -> list[str]:
    """Splits the transcript into the assistant's turns, so questions can be counted per turn."""
    positions = [match.start() for match in ASSISTANT_TURN.finditer(transcript)]
    if not positions:
        # A one-shot `claude --print` transcript carries no speaker labels: it is one assistant turn.
        return [transcript]
    turns = []
    for index, start in enumerate(positions):
        end = positions[index + 1] if index + 1 < len(positions) else len(transcript)
        chunk = transcript[start:end]
        # Cut at the next user turn inside this chunk, if any.
        chunk = re.split(r"^\s*(User|user)\s*:", chunk, maxsplit=1, flags=re.MULTILINE)[0]
        turns.append(chunk)
    return turns


def parse_turns(transcript: str) -> list[tuple[str, str]]:
    """Splits a labelled transcript into (role, text); an unlabelled one is a single assistant turn."""
    marks = list(re.finditer(r"^\s*(Assistant|User)\s*:", transcript, flags=re.MULTILINE | re.IGNORECASE))
    if not marks:
        return [("Assistant", transcript)]
    bounds = [*(mark.start() for mark in marks), len(transcript)]
    return [
        (mark.group(1).capitalize(), transcript[mark.end():end])
        for mark, end in zip(marks, bounds[1:])
    ]


CONTEXT_MARK = " \u2016 "  # separates the sentence before a question from the question itself


def questions(text: str, with_context: bool = False) -> list[str]:
    """The question sentences of a text, lower-cased, with soft-wrapped lines and markdown joined.

    With `with_context` each question is preceded by the sentence before it: "Events, meters and error reporting are on
    by default. Should any step turn any of those off?" names its subject in the first sentence."""
    # Code stays readable (step names are asked about in backticks) but its `?` can no longer end a sentence.
    readable = CODE_SPAN.sub(lambda span: span.group(0).replace("?", "\u00bf").replace("`", ""), text)
    joined = re.sub(r"(?<!\n)\n(?!\n|\s*[-*]|\s*\d+[.)])", " ", readable).replace("*", "")
    if not with_context:
        return [question.strip().lower() for question in QUESTION.findall(joined)]
    found = []
    for match in QUESTION.finditer(joined):
        # A terminator followed by whitespace ends a sentence: the dots of "0.18.f" and "1." do not.
        previous = [part for part in re.split(r"(?<=[.?!])\s+|\n", joined[:match.start()].strip()) if part.strip()]
        found.append(((previous[-1]) if previous else "").strip().lower() + CONTEXT_MARK + match.group(0).strip().lower())
    return found


def property_defaults(scenario: str) -> list[str]:
    """The literal defaults of the scenario's properties (@ScenarioParameter in Kotlin, scenario.configuration
    in YAML); a secret has none."""
    return [
        default
        for annotation in PROPERTY_ANNOTATION.findall(scenario)
        for default in PROPERTY_DEFAULT.findall(annotation)
    ] + [default.strip() for default in CONFIGURATION_DEFAULT.findall(scenario)]


def normalise(value: str) -> str:
    return re.sub(r"^https?://", "", value.strip().lower()).rstrip("/")


def unconfirmed_defaults(turns: list[tuple[str, str]], defaults: list[str]) -> list[str]:
    """Defaults the user never saw or said: absent from every user turn and from every assistant turn
    that no user turn followed (a summary written after the fact proposes nothing)."""
    seen = re.sub(r"https?://", "", " ".join(
        text.lower()
        for index, (role, text) in enumerate(turns)
        if role == "User" or any(later == "User" for later, _ in turns[index + 1:])
    ))
    return [default for default in defaults if normalise(default) not in seen]


FENCED_BLOCK = re.compile(r"```.*?```", re.DOTALL)
CONFIRMATION_REQUEST = re.compile(r"^\W*confirm\b|\bplease\s+(?:confirm|correct)\b|\bconfirm or correct\b", re.IGNORECASE)  # a request, not "I'll confirm … later"
COMPOUND = re.compile(r",\s+and\s+(?:should|do|does|is|are|can|may|would|will|what|how|where|which|who|when)\b", re.IGNORECASE)
TABLE_REFERENCE = re.compile(r"\b(?:table|above|rows|defaults?)\b", re.IGNORECASE)
PROPOSAL_INTRO = re.compile(r"\b(?:propos\w*|suggest\w*)\b", re.IGNORECASE)
LIST_MARKER = re.compile(r"^[\s\-\d.)]+")


def asks(turn: str) -> list[str]:
    """The asks of one assistant turn: what needs a decision from the user (spec amendment of 2026-10-20).

    - every question sentence is an ask, except a bare alternative ("Or …?"), which belongs to the ask before it;
    - a confirmation of a table or list already shown is ONE ask, however many rows it has: a table introduced by
      "confirm or correct" or "I'd propose these" counts once, and a `?` in a table row asks nothing;
    - a sub-bullet, a parenthetical or a trailing paragraph that asks something is an ask of its own;
    - a compound question ("A, and should B?") is two asks.
    Limit: a request without a question mark or a confirmation verb ("the same options, answered separately")
    is not seen."""
    text = FENCED_BLOCK.sub(" ", turn)
    lines, table_intro, previous, in_table = [], [], None, False
    for line in text.splitlines():
        if line.lstrip().startswith("|"):
            if not in_table and previous is not None:
                table_intro.append(previous)
            in_table = True
            continue
        in_table = False
        if line.strip():
            previous = line
        lines.append(line)
    found = [question for question in questions("\n".join(lines))]
    result = []
    for question in found:
        bare = LIST_MARKER.sub("", question)
        if result and bare.startswith("or "):
            continue
        result.append(question)
        result += [f"[compound] {question}"] * len(COMPOUND.findall(question))
    sentences = [part for part in re.split(r"(?<=[.!:])\s+|\n", "\n".join(lines)) if part.strip()]
    about_the_table = any(table_intro) and any(TABLE_REFERENCE.search(ask) for ask in result)
    if not about_the_table:  # "Please confirm …" and "is the table above right?" are the same decision, not two
        result += [f"[confirmation] {part.strip()}" for part in sentences if "?" not in part and CONFIRMATION_REQUEST.search(part)]
    for intro in table_intro:
        if "?" not in intro and not CONFIRMATION_REQUEST.search(intro) and PROPOSAL_INTRO.search(intro):
            result.append(f"[table] {intro.strip()}")
    return result


def count_asks(turn: str) -> int:
    return len(asks(turn))


LIST_ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*])\s+", re.MULTILINE)


CODE_SPAN = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)
QUESTION_MARK = re.compile(r"\?(?=\s|$|[*_)])")  # a `?` ending a sentence, not the one of `/items?limit=…`


def prose(text: str) -> str:
    """The text without code: a `?` in a URL or a snippet is not a question."""
    return CODE_SPAN.sub(" ", text)


def count_questions(turn: str) -> int:
    """Counts the questions a turn asks: every `?` in prose, but one per numbered or bulleted item.

    An item that words its question twice ("Is that right? Or do you want X?") is still one
    question put to the user, whereas two prose questions in a row are two.
    """
    turn = prose(turn)
    starts = [match.start() for match in LIST_ITEM.finditer(turn)]
    if not starts:
        return len(QUESTION_MARK.findall(turn))
    items = [turn[a:b] for a, b in zip(starts, [*starts[1:], len(turn)])]
    return len(QUESTION_MARK.findall(turn[:starts[0]])) + sum(bool(QUESTION_MARK.search(item)) for item in items)


TCP_STEP = re.compile(r"\.tcp(?:With)?\s*[({]|\bnetty\.tcp(?:With)?\s*:")
STEP_NAME = re.compile(r'\bname\s*[=:]\s*"?([a-z0-9]+(?:-[a-z0-9]+)*)"?')


def reuse_questions_per_step(asked: list[str], scenario: str) -> tuple[bool, str]:
    """Whether every TCP step after the first was the subject of a reuse question naming both steps.

    The first TCP step opens the connection, so it has nothing to reuse: with T TCP steps, T - 1 questions are
    required, each naming at least two step names of the scenario (the step and the one whose connection it reuses)."""
    steps = len(TCP_STEP.findall(scenario))
    names = {name.lower() for name in STEP_NAME.findall(scenario)}
    reuse = [question for question in asked if TCP_REUSE.search(question) and "http" not in question]
    naming_both = [question for question in reuse if sum(name in question for name in names) >= 2]
    required = max(steps - 1, 0)
    return len(naming_both) >= required, (
        f"{steps} TCP steps need {required} reuse questions naming both steps; {len(reuse)} reuse questions were asked, "
        f"{len(naming_both)} of them naming two step names."
    )


ASKING_FOR_TARGETS = re.compile(r"\btargets?\b|\bexport\w*\b|\bwhere\b[^.?!\n]{0,60}\bgo\b|\bsent\b|\bsend\b")
NAMED_TARGET = r"\b{kind}\b[^.?!\n]{{0,60}}?\b(?:to|into)\s+[a-z]\w+"


def observability_asked(transcript: str) -> tuple[bool, str]:
    """FR-11: the skill asks where events and where meters go, as separate choices, unless the request already names both.

    Only assistant turns that a user turn follows can ask: the closing summary of a generation that says "I haven't asked
    where events go" must not count as asking. A line that names "Meters export target" counts even without a question mark.
    A generation that reaches the yml without that question exports nowhere without the user having decided it."""
    turns = parse_turns(transcript)
    first_request = next((text.lower() for role, text in turns if role == "User"), "")
    answerable = [
        text for index, (role, text) in enumerate(turns)
        if role == "Assistant" and any(later == "User" for later, _ in turns[index + 1:])
    ]
    lines = [
        line.strip().lower().replace("*", "").replace("`", "")
        for text in answerable for line in re.split(r"(?<=[.?!])\s+|\n", text) if line.strip()
    ]
    covered = {}
    for kind in ("events", "meters"):
        named = re.search(NAMED_TARGET.format(kind=kind), first_request)
        asked_about = any(re.search(rf"\b{kind}\b", line) and ASKING_FOR_TARGETS.search(line) for line in lines)
        covered[kind] = "named in the request" if named else "asked" if asked_about else None
    missing = [kind for kind, how in covered.items() if how is None]
    return not missing, (
        "events and meters targets: " + ", ".join(f"{kind} {how}" for kind, how in covered.items())
        if not missing else "Nobody decided where " + " and ".join(missing) + " go: the question was not asked and the request does not name a target."
    )


def check(transcript: str, uses_tcp: bool, scenario: str | None = None, expected: list[str] = (),
          per_step_tcp: bool = False) -> Report:
    report = Report()
    turns = assistant_turns(transcript)
    questions_per_turn = [count_questions(turn) for turn in turns]  # legacy unit: one per list item, kept for comparison
    asks_per_turn = [count_asks(turn) for turn in turns]
    report.metrics["assistant_turns"] = len(turns)
    report.metrics["questions"] = sum(questions_per_turn)
    report.metrics["max_questions_per_turn"] = max(questions_per_turn, default=0)
    report.metrics["max_asks_per_turn"] = max(asks_per_turn, default=0)

    asked = questions(" \n\n".join(text for role, text in parse_turns(transcript) if role == "Assistant"))
    http_questions = [q for q in asked if HTTP_REUSE.search(q)]
    report.add(
        "no-http-reuse-question",
        not http_questions,
        "The HTTP strategy is decided (WARMUP, not shared), so it must not be asked about: "
        + " | ".join(http_questions),
    )

    if uses_tcp:
        report.add(
            "tcp-reuse-question-asked",
            any(TCP_REUSE.search(q) and "http" not in q for q in asked),
            "Every TCP step must be the subject of a connection-reuse question.",
        )

    if scenario is not None:
        report.add("observability-question-asked", *observability_asked(transcript))

    if per_step_tcp and scenario is not None:
        passed, detail = reuse_questions_per_step(asked, scenario)
        report.add("tcp-reuse-question-per-step", passed, detail)

    asked_in_context = questions(" \n\n".join(text for role, text in parse_turns(transcript) if role == "Assistant"), with_context=True)
    monitoring_questions = []
    for item in asked_in_context:
        context, _, question = item.rpartition(CONTEXT_MARK)
        # The question itself must propose switching something off; its subject may sit in the sentence before.
        if OPT_OUT.search(question) and MONITORED.search(context + " " + question):
            monitoring_questions.append(question)
    report.metrics["monitoring_questions"] = len(monitoring_questions)
    report.add(
        "monitoring-question-asked-once",
        len(monitoring_questions) == 1,
        f"The monitoring opt-out question was asked {len(monitoring_questions)} time(s); it must be asked exactly once.",
    )

    if scenario is None:
        proposed = PROPERTY_DEFAULT_PROPOSAL.search(transcript)
        missing = [] if proposed and CONFIRMATION.search(transcript[proposed.end():]) else ["(no proposal)"]
    else:
        missing = unconfirmed_defaults(parse_turns(transcript), property_defaults(scenario))
    report.add(
        "property-defaults-confirmed",
        not missing,
        "Every property default must be proposed to the user and confirmed before it is used; "
        "never proposed: " + ", ".join(missing),
    )

    search = WEB_SEARCH.search(transcript)
    if search:
        consent_asked = CONSENT_REQUEST.search(transcript[:search.start()])
        answered = consent_asked and CONFIRMATION.search(transcript[consent_asked.end():search.start()])
        report.add(
            "consent-before-web-search",
            bool(answered),
            "A web search happened without the user's explicit consent.",
        )
    else:
        report.add("consent-before-web-search", True, "No web search happened.")

    for spec in expected:
        name, _, regex = spec.partition("=")
        report.add(name, bool(re.search(regex, transcript)), f"The conversation must match /{regex}/.")

    report.add(
        "at-most-four-asks-per-turn",
        report.metrics["max_asks_per_turn"] <= 4,
        f"One turn made {report.metrics['max_asks_per_turn']} asks needing a decision; the limit is 4.",
    )
    return report


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Run the conversation-level acceptance checks.")
    parser.add_argument("transcript", help="transcript file, or - for stdin")
    parser.add_argument("--uses-tcp", action="store_true", help="the scenario contains TCP steps")
    parser.add_argument("--scenario", type=pathlib.Path, help="the generated scenario, to check its property defaults")
    parser.add_argument("--expect", action="append", default=[], metavar="NAME=REGEX",
                        help="the conversation must match REGEX (repeatable); reported as check NAME")
    parser.add_argument("--per-step-tcp", action="store_true",
                        help="require a reuse question for every TCP step after the first (needs --scenario)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = parser.parse_args(argv)

    if args.transcript == "-":
        text = sys.stdin.read()
    else:
        path = pathlib.Path(args.transcript)
        if not path.is_file():
            print(f"Transcript not found: {args.transcript}", file=sys.stderr)
            raise SystemExit(2)
        text = path.read_text(encoding="utf-8", errors="replace")

    scenario = args.scenario.read_text(encoding="utf-8") if args.scenario else None
    report = check(text, args.uses_tcp, scenario, args.expect, args.per_step_tcp)
    if args.json:
        json.dump(report.as_dict(), sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        for name, result in report.checks.items():
            mark = "PASS" if result["passed"] else "FAIL"
            print(f"[{mark}] {name}" + (f" — {result['detail']}" if not result["passed"] else ""))
        print(f"\nmetrics: {report.metrics}")
        print("ALL CHECKS PASSED" if report.passed else "SOME CHECKS FAILED")
    raise SystemExit(0 if report.passed else 1)


if __name__ == "__main__":
    main()
