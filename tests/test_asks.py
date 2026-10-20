"""The unit of the question limit: an ask that needs a decision from the user (spec amendment, 2026-10-20).

Rules under test, each with the real turn that caused it (tests/fixtures/turns/):
- every question sentence is one ask; a bare alternative ("Or …?") belongs to the ask before it;
- a confirmation of an already-shown table or list is ONE ask, however many rows it has (and a `?` inside a table row asks nothing);
- a sub-bullet, a parenthetical or a trailing paragraph that asks something is an ask of its own;
- the cap stays four per turn.
Known limit, stated by a test: a request without a question mark ("the same options, answered separately") is not seen.
"""

import importlib.util
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
TURNS = REPO / "tests" / "fixtures" / "turns"
sys.path.insert(0, str(REPO / "evals"))
spec = importlib.util.spec_from_file_location("check_transcript", REPO / "evals" / "check_transcript.py")
check_transcript = importlib.util.module_from_spec(spec)
sys.modules["check_transcript"] = check_transcript
spec.loader.exec_module(check_transcript)


def asks(name):
    return check_transcript.count_asks((TURNS / f"{name}.txt").read_text())


BREACHES = [
    # (turn, asks under the new unit, why)
    ("eval10-run3-turn3", 7, "monitoring; which fields follow; price encoding; two sub-bullets (instrument id, length prefix); the trailing "
                             "paragraph (is queries-per-connection a property?); and the properties table, which is ONE ask whatever its rows"),
    ("eval19-run2-turn3", 8, "three numbered items carrying 4 + 3 + 1 asks: prefix width AND endianness (a compound question is two asks), "
                             "'Is that right?', whether the length counts only the string; whether the engine replies, what a reply looks like, "
                             "whether to assert; the variable name"),
    ("eval17-97991c0-turn1", 10, "the whole gate in one turn: web search; journey (a compound: which operations, and what to check); profile; the "
                                 "properties table (ONE); monitoring; where events and meters go; report publication AND live console (compound); package"),
    ("eval9-b2db9bc-turn1", 6, "package; stage duration; one search or loop; think time; success criteria; and the three bulleted options of "
                               "the success question are ONE ask (the 'Or …' options belong to the first)"),
    ("eval14-969e099-turn1", 5, "four numbered asks plus the trailing paragraph after the nested bullets"),
    ("eval15-opus-turn3", 6, "monitoring + the optional events=false; the properties table (ONE, 'confirm or correct'); two endpoint asks; the report"),
    ("eval10-run3-turn2", 12, "four numbered items carrying 3 + 6 + 2 + 1 asks (one compound): the old per-item unit scored this turn 4"),
]
WITHIN_OR_AT_THE_LIMIT = [
    ("eval13-gate-turn3", 4, "four asks, one per item: exactly at the limit, passes"),
    ("eval17-pacing-turn3", 3, "KNOWN LIMIT: item 4 ('Meters targets: the same options, answered separately.') asks without a question mark; "
                               "the turn really asks 4, the checker sees 3. Still within the cap either way"),
]
STRICTER_UNDER_THE_NEW_UNIT = [
    ("eval19-run1-turn2-reuse", 5, "the two reuse questions, the prefix width, what to assert AND the trailing 'Do you want any other checks?': "
                                   "4 items under the old unit, 5 asks"),
    ("eval10-opus-turn2-template", 5, "template, framing (the parenthetical 'does it count itself?' is the only ask of that item), "
                                      "query content 2, assertions 1: 4 items under the old unit"),
]


@pytest.mark.parametrize("name,expected,why", BREACHES, ids=[b[0] for b in BREACHES])
def test_the_breaches_score_over_four(name, expected, why):
    assert asks(name) == expected, why
    assert asks(name) > 4


@pytest.mark.parametrize("name,expected,why", WITHIN_OR_AT_THE_LIMIT, ids=[b[0] for b in WITHIN_OR_AT_THE_LIMIT])
def test_turns_at_or_under_the_cap_stay_there(name, expected, why):
    assert asks(name) == expected, why
    assert asks(name) <= 4


@pytest.mark.parametrize("name,expected,why", STRICTER_UNDER_THE_NEW_UNIT, ids=[b[0] for b in STRICTER_UNDER_THE_NEW_UNIT])
def test_turns_the_old_unit_let_through_now_score_five(name, expected, why):
    assert asks(name) == expected, why


def test_a_table_of_eight_rows_to_confirm_is_one_ask():
    table = "| Key | Default |\n|---|---|\n" + "".join(f"| `k{i}` | `v{i}` |\n" for i in range(8))
    assert check_transcript.count_asks("Please confirm or correct this table.\n\n" + table) == 1
    assert check_transcript.count_asks("I'd propose these:\n\n" + table) == 1
    assert check_transcript.count_asks("Is this right?\n\n" + table) == 1  # the question is not counted twice


def test_a_question_mark_in_a_table_row_or_a_code_span_asks_nothing():
    assert check_transcript.count_asks("| `GET /items?limit=10` | none? |\n|---|---|\n\nThe URL is `/api/cart?page=1`.") == 0


def test_a_bare_alternative_belongs_to_the_ask_before_it():
    assert check_transcript.count_asks("Is it only a 200?\nOr a latency target?\nOr a response shape?") == 1
    assert check_transcript.count_asks("Is it only a 200? Which latency target?") == 2


def test_a_sub_bullet_a_parenthetical_and_a_trailing_paragraph_each_count():
    turn = "1. Load profile?\n   - How long is the stage?\n   - What think time (1 s?)\n\n   Do you want the recommended shape?\n"
    assert check_transcript.count_asks(turn) == 4


def test_a_compound_question_is_two_asks():
    assert check_transcript.count_asks("Which operations should it call, and what should each check in the response?") == 2
    assert check_transcript.count_asks("Should it ramp over two minutes, or over five?") == 1  # an alternative is one decision


def test_the_check_fails_a_turn_over_four_asks_and_reports_both_units(tmp_path):
    import json
    import subprocess

    turn = (TURNS / "eval14-969e099-turn1.txt").read_text()
    process = subprocess.run(
        [sys.executable, str(REPO / "evals" / "check_transcript.py"), "-", "--json"],
        input="User: x\nAssistant:\n" + turn, capture_output=True, text=True,
    )
    report = json.loads(process.stdout)
    assert not report["checks"]["at-most-four-asks-per-turn"]["passed"]
    assert report["metrics"]["max_asks_per_turn"] == 5 and report["metrics"]["max_questions_per_turn"] == 5


def test_a_promise_to_confirm_later_asks_nothing_but_a_request_to_confirm_does():
    """Real wording of Sonnet evals 8 and 16: 'I'll confirm the property table with you before generating.'"""
    assert check_transcript.count_asks("I'll confirm the property table with you before generating.") == 0
    assert check_transcript.count_asks("- I'll confirm those two report choices in a later phase.") == 0
    assert check_transcript.count_asks("Confirm or correct this table.") == 1
    assert check_transcript.count_asks("Please confirm the defaults.") == 1


def test_a_table_confirmed_by_a_request_and_by_a_question_is_one_ask():
    """Sonnet eval 17 (20261020-120844), turn 4: 'Please confirm it or correct it, mainly the new rows:' before the table and 'is the table above right?'
    after it are the same decision. Report publication (2), the live console (1) and factory tags (1) make four asks in all, not five."""
    turn = (TURNS / "eval17-lastround-turn4-table-question-and-request.txt").read_text()
    assert check_transcript.count_asks(turn) == 4
