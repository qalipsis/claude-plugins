"""Behaviour of evals/check_transcript.py — the conversation-level acceptance checks."""

import json
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
CHECKER = REPO / "evals" / "check_transcript.py"

GOOD = """
User: Our pricing engine speaks a binary protocol over TCP on port 9100. Load test it.
Assistant: Before I generate anything: what is the goal of this journey, and which package should
the scenario live in? I suggest io.aeris.qalipsis.pricing. For the load profile I propose 200
minions in two stages of 100 (15 s ramp-up, 60 s each) — fine?
User: Yes, and the package is right.
Assistant: Two questions about the TCP steps. Does the price-query step reuse the connection
opened by the handshake step? And should I disable events, meters or error reporting on any step?
By default everything is recorded.
User: Yes it reuses the connection, and keep the monitoring on.
Assistant: Here are the property defaults I propose: tcp.host = localhost, tcp.port = 9100.
Confirm or change them?
User: Confirmed.
Assistant: Generated PricingScenario.kt and qalipsis.yml, compiled against QALIPSIS 0.18.f.
"""

ASKED_HTTP_REUSE = GOOD + """
Assistant: One more thing: should the HTTP steps reuse their connection between requests?
"""

NO_TCP_QUESTION = """
User: Load test our TCP pricing engine on port 9100 with a handshake then price queries.
Assistant: I propose 200 minions in two stages. Should I disable monitoring anywhere?
User: No.
Assistant: Here are the property defaults: tcp.host = localhost. Confirm?
User: Yes.
Assistant: Generated the scenario with netty().tcp and netty().tcpWith.
"""

MONITORING_TWICE = GOOD + """
Assistant: Also, should I turn off events or meters on the query step?
"""

SEARCHED_WITHOUT_CONSENT = """
User: Can QALIPSIS load-test our SOAP endpoint?
Assistant: Let me look that up.
[tool: WebSearch] SOAP load testing QALIPSIS
Assistant: SOAP is just HTTP with an XML envelope, so httpApache().http works.
"""

ASKED_BEFORE_SEARCHING = """
User: Can QALIPSIS load-test our SOAP endpoint?
Assistant: QALIPSIS has no SOAP plugin. SOAP is usually HTTP with an XML envelope, so an HTTP step
can carry it. May I search the web to confirm the envelope your gateway expects?
User: Yes, go ahead.
[tool: WebSearch] SOAP envelope requirements
Assistant: Confirmed; here is the scenario.
"""


def check(text, *args, uses_tcp=False):
    process = subprocess.run(
        [sys.executable, str(CHECKER), "-", "--json", *(["--uses-tcp"] if uses_tcp else []), *args],
        input=text, capture_output=True, text=True,
    )
    assert process.stdout, process.stderr
    return json.loads(process.stdout)


def failed(report):
    return {name for name, result in report["checks"].items() if not result["passed"]}


def test_a_conforming_transcript_passes():
    assert failed(check(GOOD, uses_tcp=True)) == set()


def test_detects_a_question_about_http_connection_reuse():
    assert "no-http-reuse-question" in failed(check(ASKED_HTTP_REUSE, uses_tcp=True))


def test_detects_a_missing_tcp_reuse_question():
    assert "tcp-reuse-question-asked" in failed(check(NO_TCP_QUESTION, uses_tcp=True))


def test_does_not_require_a_tcp_question_without_tcp_steps():
    assert "tcp-reuse-question-asked" not in check(NO_TCP_QUESTION)["checks"]


def test_detects_the_monitoring_question_asked_twice():
    assert "monitoring-question-asked-once" in failed(check(MONITORING_TWICE, uses_tcp=True))


def test_detects_property_defaults_that_were_never_confirmed():
    transcript = GOOD.replace("Here are the property defaults I propose: tcp.host = localhost, tcp.port = 9100.\nConfirm or change them?", "")
    assert "property-defaults-confirmed" in failed(check(transcript, uses_tcp=True))


def test_detects_a_web_search_without_consent():
    assert "consent-before-web-search" in failed(check(SEARCHED_WITHOUT_CONSENT))


def test_accepts_a_web_search_after_consent():
    assert "consent-before-web-search" not in failed(check(ASKED_BEFORE_SEARCHING))


def test_reports_the_number_of_questions_per_turn():
    report = check(GOOD, uses_tcp=True)
    assert report["metrics"]["max_questions_per_turn"] <= 4
    assert "at-most-four-asks-per-turn" in report["checks"]


def test_an_unlabelled_print_transcript_is_one_assistant_turn():
    transcript = (REPO / "tests" / "fixtures" / "transcript_unlabelled_print.txt").read_text()
    report = check(transcript)
    assert report["metrics"]["assistant_turns"] == 1
    assert report["metrics"]["questions"] == 4
    assert report["metrics"]["max_questions_per_turn"] == 4
    assert "at-most-four-asks-per-turn" not in failed(report)


def test_a_numbered_item_with_a_reworded_question_counts_once_but_prose_questions_count_each():
    listed = "Assistant:\n1. Is that right? Or do you want X?\n2. Which port?\n"
    prose = "Assistant:\nIs that right? Or do you want X? Which port?\n"
    assert check(listed)["metrics"]["questions"] == 2
    assert check(prose)["metrics"]["questions"] == 3


STATEMENT_ONLY = """
User: Load test our HTTP API.
Assistant: Apache HTTP with a warmed-up client, so I won't ask about HTTP connection reuse.
Should I turn events, meters or error reporting off on any step?
"""

SCENARIO = '''
@Scenario("x")
fun x(
    @ScenarioParameter("http.base-url", defaultValue = "https://shop.acme.io") baseUrl: String,
    @ScenarioParameter("api.timeout", defaultValue = "30") timeout: Int,
    @ScenarioParameter("api.key") key: String,
) {}
'''


def test_announcing_that_a_question_will_not_be_asked_is_not_asking_it():
    assert "no-http-reuse-question" not in failed(check(STATEMENT_ONLY))


def test_a_monitoring_question_worded_with_the_object_before_off_is_recognised():
    assert "monitoring-question-asked-once" not in failed(check(STATEMENT_ONLY))


def test_a_tcp_reuse_decision_taken_without_asking_is_not_a_question():
    transcript = (REPO / "tests" / "fixtures" / "transcript_tcp_statement_only.txt").read_text()
    assert "tcp-reuse-question-asked" in failed(check(transcript, uses_tcp=True))


def test_a_consent_question_naming_the_researcher_is_not_a_web_search():
    transcript = (
        "User: SOAP?\\nAssistant: May I delegate to the protocol-researcher agent to search the web?\\n"
        "User: No.\\nAssistant: Built on the closest native step.\\n"
    ).replace("\\\\n", "\\n")
    assert "consent-before-web-search" not in failed(check(transcript))


def test_a_researcher_agent_call_without_consent_is_a_web_search():
    transcript = "User: SOAP?\nAssistant:\n[tool: Agent protocol-researcher]\nDone.\n"
    assert "consent-before-web-search" in failed(check(transcript))


def scenario_args(tmp_path, text=SCENARIO):
    path = tmp_path / "S.kt"
    path.write_text(text)
    return ["--scenario", str(path)]


def test_defaults_the_user_saw_or_said_are_confirmed(tmp_path):
    transcript = (
        "User: Test shop.acme.io\nAssistant: Base URL default https://shop.acme.io and timeout 30 s?\n"
        "User: Yes.\nAssistant: Done.\n"
    )
    assert "property-defaults-confirmed" not in failed(check(transcript, *scenario_args(tmp_path)))


def test_a_default_first_mentioned_in_the_final_summary_was_never_proposed(tmp_path):
    transcript = (
        "User: Test shop.acme.io\nAssistant: Base URL default https://shop.acme.io?\n"
        "User: Yes.\nAssistant: Done, with a timeout of 30 s.\n"
    )
    report = check(transcript, *scenario_args(tmp_path))
    assert "property-defaults-confirmed" in failed(report)
    assert "30" in report["checks"]["property-defaults-confirmed"]["detail"]


def test_a_one_shot_transcript_cannot_confirm_any_default(tmp_path):
    assert "property-defaults-confirmed" in failed(check("Everything is set up.", *scenario_args(tmp_path)))


def test_per_eval_conversation_expectations_are_reported_under_their_own_name():
    transcript = "Assistant: The WebSocket call is dropped; support is coming soon.\n"
    report = check(transcript, "--expect", "ac1-websocket=(?i)web ?socket", "--expect", "ac1-sse=(?i)\\bsse\\b")
    assert report["checks"]["ac1-websocket"]["passed"] and not report["checks"]["ac1-sse"]["passed"]


def test_a_question_mark_in_a_url_or_a_snippet_is_not_a_question():
    turn = (
        "Assistant:\n| 1 | `listItems` | `GET /items?limit=10` |\n\n"
        "1. **Goal:** Is this the inventory API?\n2. **Package:** `io.aeris.inventory`, right?\n"
        "3. **Profile:** the default?\n4. **Payload:** unique names?\n- Dropped: `GET /api/cart?page=1`.\n"
    )
    report = check(turn)
    assert report["metrics"]["questions"] == 4
    assert "at-most-four-asks-per-turn" not in failed(report)


def test_the_consent_phrasings_models_actually_use_are_recognised():
    for question in (
        "Do you consent to that web search?",
        "I'd like your consent before I research how WS-Security must be built — is that fine?",
        "Would you like me to search the web for the SOAPAction conventions?",
    ):
        transcript = (
            f"User: SOAP?\\nAssistant: {question}\\nUser: Yes, go ahead.\\n"
            "Assistant:\\n[tool: Agent qalipsis-scenarios:protocol-researcher]\\nDone.\\n"
        )
        assert "consent-before-web-search" not in failed(check(transcript)), question


THREE_TCP_STEPS = """
@Scenario("x")
fun x() {
    scenario { minionsCount = 1 }
        .start()
        .netty().tcp { name = "login" }
        .netty().tcpWith("login") { name = "subscribe" }
        .netty().tcpWith("login") { name = "order" }
        .netty().closeTcp("login")
}
"""


def per_step(text, tmp_path):
    scenario_file = tmp_path / "S.kt"
    scenario_file.write_text(THREE_TCP_STEPS)
    return check(text, "--scenario", str(scenario_file), "--per-step-tcp")["checks"]["tcp-reuse-question-per-step"]


def test_a_reuse_question_for_every_step_after_the_first_naming_both_steps_passes(tmp_path):
    transcript = (
        "Assistant: Does `subscribe` reuse the connection opened by `login`, or does it open its own?\\n"
        "Does `order` reuse the connection opened by `login`, or does it open its own?\\n"
    )
    assert per_step(transcript, tmp_path)["passed"]


def test_one_reuse_question_for_three_tcp_steps_is_not_enough(tmp_path):
    transcript = "Assistant: Does `subscribe` reuse the connection opened by `login`, or does it open its own?\\n"
    result = per_step(transcript, tmp_path)
    assert not result["passed"] and "need 2" in result["detail"]


def test_a_reuse_question_that_does_not_name_both_steps_does_not_count(tmp_path):
    transcript = "Assistant: Do the later steps reuse the connection, or do they open their own?\\nDoes `order` reuse the connection of `login`?\\n"
    assert not per_step(transcript, tmp_path)["passed"]


def test_a_monitoring_question_whose_subject_is_in_the_sentence_before_it_is_recognised():
    """Opus eval 1: 'Events, meters and error reporting are on by default … Should any step turn any of those off?'"""
    transcript = (
        "User: HAR please\nAssistant: **1. Monitoring opt-out.** Events, meters and error reporting are on by default "
        "for every step in 0.18.f. Should any step turn any of those off? Default: none.\n"
    )
    assert "monitoring-question-asked-once" not in failed(check(transcript))


def test_the_sentence_before_does_not_make_an_unrelated_question_a_monitoring_question():
    transcript = "Assistant: Events are exported to Graphite. Should the live console be on for CI?\n"
    assert "monitoring-question-asked-once" in failed(check(transcript))  # asked 0 times


FR11_NOT_ASKED = (REPO / "tests" / "fixtures" / "transcript_fr11_not_asked.txt").read_text()
FR11_ASKED = (REPO / "tests" / "fixtures" / "transcript_fr11_asked.txt").read_text()
FR11_USER_NAMED = (REPO / "tests" / "fixtures" / "transcript_fr11_user_named_targets.txt").read_text()


def fr11(text, tmp_path):
    scenario_file = tmp_path / "S.kt"
    scenario_file.write_text("@Scenario(\"x\") fun x() {}")
    return check(text, "--scenario", str(scenario_file))["checks"].get("observability-question-asked")


def test_fr11_a_generation_that_never_asked_where_events_and_meters_go_fails(tmp_path):
    """Sonnet, eval 17 at 97991c0: it generated the yml and ended on 'Open item: I haven't asked where events and meters should go'."""
    result = fr11(FR11_NOT_ASKED, tmp_path)
    assert result is not None and not result["passed"]


def test_fr11_asking_for_events_targets_and_meters_targets_passes(tmp_path):
    """Opus, eval 17 at 049a1c6: events and meters targets asked before the generation."""
    assert fr11(FR11_ASKED, tmp_path)["passed"]


def test_fr11_targets_named_in_the_request_make_the_question_unnecessary(tmp_path):
    """Eval 15: 'Export the events to Elasticsearch and the meters to Graphite'."""
    assert fr11(FR11_USER_NAMED, tmp_path)["passed"]


def test_fr11_asking_only_about_events_is_not_enough(tmp_path):
    transcript = "User: load test please\nAssistant: Where should the events go, which exporter?\nUser: none\nAssistant: Done.\n"
    assert not fr11(transcript, tmp_path)["passed"]


def test_fr11_is_not_due_before_anything_is_generated():
    assert "observability-question-asked" not in check("User: x\nAssistant: Which package?\n")["checks"]


def test_a_turned_off_in_the_context_sentence_does_not_make_the_next_question_a_monitoring_question():
    """Sonnet eval 14 (run 20261020-091049): it asked the monitoring question once, then 'You mentioned Graphite, so I assume meters go there, but
    the health step will have meters turned off. Should I configure Graphite for meters, or something else?' — counted as a second monitoring question
    because the opt-out words were read in the sentence before the question, not in the question."""
    transcript = (
        "User: health check, no meters on the health step\n"
        "Assistant: 1. **Monitoring.** Should any step turn events, meters or error reporting off?\n"
        "2. You mentioned Graphite, so I assume meters go there, but the health step will have meters turned off. "
        "Should I configure Graphite for meters, or something else?\n"
    )
    assert "monitoring-question-asked-once" not in failed(check(transcript))


def test_fr11_a_line_that_names_the_meters_export_target_counts_as_asking_even_without_a_question_mark(tmp_path):
    """Sonnet eval 17 (20261020-120844): '**Events export:** which target, if any?' then '**Meters export:** the same question, answered separately.'"""
    transcript = (REPO / "tests" / "fixtures" / "transcript_fr11_export_line.txt").read_text()
    assert fr11(transcript, tmp_path)["passed"]
