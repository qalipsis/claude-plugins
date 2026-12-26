"""Behaviour of the eval harness helpers: the conversation driver and the run summariser."""

import importlib.util
import json
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]


sys.path.insert(0, str(REPO / "evals"))  # the harness modules import each other (budget)


def load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "evals" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


drive_eval = load("drive_eval")
summarize_run = load("summarize_run")


def result_event(text, denials=(), cost=0.1):
    return {"type": "result", "result": text, "permission_denials": list(denials), "total_cost_usd": cost}


def tool_event(name):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": {}}]}}


def test_summarize_extracts_text_tool_calls_and_denials():
    events = [tool_event("Bash"), result_event(" done ", denials=[{"tool_name": "Bash"}])]
    turn = drive_eval.summarize(events)
    assert turn["text"] == "done"
    assert [call["name"] for call in turn["tool_calls"]] == ["Bash"]
    assert turn["denials"] == [{"tool_name": "Bash"}]


def test_transcript_is_labelled_and_marks_tool_calls(tmp_path):
    turns = [
        {"role": "User", "text": "load test please"},
        {"role": "Assistant", "text": "which package?", "tool_calls": [{"name": "WebSearch", "input": {}}]},
    ]
    rendered = drive_eval.render_transcript(turns)
    assert rendered == "User:\nload test please\n\nAssistant:\n[tool: WebSearch]\nwhich package?\n"


def test_an_untouched_fixture_is_not_a_deliverable_but_an_edited_one_is(tmp_path):
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "broken.kt").write_text("old")
    work = tmp_path / "work"
    (work / "tests" / "fixtures").mkdir(parents=True)
    copy = work / "tests" / "fixtures" / "broken.kt"
    copy.write_text("old")
    assert not drive_eval.deliverables_exist(work, fixtures, needs_yml=False)
    copy.write_text("new")
    assert drive_eval.deliverables_exist(work, fixtures, needs_yml=False)


def test_a_scenario_needs_its_yml_unless_the_eval_says_otherwise(tmp_path):
    (tmp_path / "src" / "main" / "kotlin" / "a" / "b").mkdir(parents=True)
    (tmp_path / "src" / "main" / "kotlin" / "a" / "b" / "S.kt").write_text("class S")
    assert not drive_eval.deliverables_exist(tmp_path, tmp_path / "none")
    assert drive_eval.deliverables_exist(tmp_path, tmp_path / "none", needs_yml=False)
    (tmp_path / "qalipsis.yml").write_text("a: b")
    assert drive_eval.deliverables_exist(tmp_path, tmp_path / "none")


def test_a_yaml_scenario_is_a_deliverable_but_qalipsis_yml_alone_is_not(tmp_path):
    (tmp_path / "qalipsis.yml").write_text("a: b")
    assert not drive_eval.deliverables_exist(tmp_path, tmp_path / "none")
    (tmp_path / "checkout-journey.yaml").write_text("qalipsis: 1")
    assert drive_eval.deliverables_exist(tmp_path, tmp_path / "none")
    assert drive_eval.scenario_files(tmp_path, tmp_path / "none") == [tmp_path / "checkout-journey.yaml"]


def test_compiler_copies_do_not_count_as_deliverables(tmp_path):
    (tmp_path / ".validation" / "src").mkdir(parents=True)
    (tmp_path / ".validation" / "src" / "S.kt").write_text("class S")
    (tmp_path / ".validation" / "qalipsis.yml").write_text("a: b")
    assert not drive_eval.deliverables_exist(tmp_path, tmp_path / "none")


def test_the_conversation_ends_once_both_files_exist(tmp_path, monkeypatch):
    replies = iter(["which package?", "files written"])
    calls = []

    def fake_run_claude(args, prompt, cwd):
        calls.append(prompt)
        if "ORIGINAL REQUEST" in prompt:
            return [result_event("yes, io.aeris.demo")]
        reply = next(replies)
        if reply == "files written":
            (cwd / "S.kt").write_text("class S")
            (cwd / "qalipsis.yml").write_text("a: b")
        return [result_event(reply)]

    monkeypatch.setattr(drive_eval, "run_claude", fake_run_claude)
    summary = drive_eval.drive(
        {"prompt": "load test"}, tmp_path, tmp_path / "none", "model", "plugin", "user-model", max_turns=5,
    )
    assert summary["turns"] == 2 and summary["deliverables"]
    transcript = (tmp_path / "transcript.txt").read_text()
    assert transcript.index("which package?") < transcript.index("yes, io.aeris.demo") < transcript.index("files written")


def test_the_conversation_stops_at_the_turn_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(drive_eval, "run_claude", lambda args, prompt, cwd: [result_event("still asking?")])
    summary = drive_eval.drive({"prompt": "x"}, tmp_path, tmp_path / "none", "m", "p", "u", max_turns=3)
    assert summary["turns"] == 3 and not summary["deliverables"]


def test_summary_computes_the_pass_rate_per_criterion_over_applicable_evals(tmp_path):
    for name, tcp_asked, status in (("eval-1-a", True, "0"), ("eval-2-b", False, "1")):
        directory = tmp_path / name
        directory.mkdir()
        (directory / "check_transcript.json").write_text(
            json.dumps({"checks": {"tcp-reuse-question-asked": {"passed": tcp_asked}}})
        )
        (directory / "validate.status").write_text(status)
    (tmp_path / "eval-3-c").mkdir()  # no TCP step, no compiler run: only "verified" applies
    (tmp_path / "eval-3-c" / "check_output.json").write_text('{"checks": {}}')
    summary = summarize_run.summarize(tmp_path, "m")
    assert summary["criteria"]["AC-4"] == {"passed": 1, "applicable": 2}
    assert summary["criteria"]["verified"] == {"passed": 1, "applicable": 3}
    assert summary["failed_checks"]["tcp-reuse-question-asked"] == ["eval-2-b"]


def test_a_failed_call_is_recorded_and_not_scored(tmp_path, monkeypatch):
    failing = {"type": "result", "result": "Credit balance is too low", "is_error": True}
    monkeypatch.setattr(drive_eval, "run_claude", lambda args, prompt, cwd: [failing])
    summary = drive_eval.drive({"prompt": "x"}, tmp_path / "eval-1-a", tmp_path / "none", "m", "p", "u", max_turns=3)
    assert summary["error"] == "Credit balance is too low"

    run = tmp_path / "run"
    (run / "eval-1-a").mkdir(parents=True)
    (run / "eval-1-a" / "drive.json").write_text(json.dumps(summary))
    (run / "eval-2-b").mkdir()  # the driver never produced a result
    scored = summarize_run.summarize(run, "m")
    assert scored["evals"] == {}
    assert set(scored["not_scored"]) == {"eval-1-a", "eval-2-b"}


def test_checks_an_eval_declares_not_applicable_are_left_out_of_the_rates(tmp_path):
    evals = tmp_path / "evals.json"
    evals.write_text(json.dumps({"evals": [{"id": 7, "skip_checks": ["monitoring-question-asked-once"]}]}))
    run = tmp_path / "run"
    (run / "eval-7-fix").mkdir(parents=True)
    (run / "eval-7-fix" / "check_transcript.json").write_text(json.dumps({"checks": {
        "monitoring-question-asked-once": {"passed": False}, "no-http-reuse-question": {"passed": True},
    }}))
    summary = summarize_run.summarize(run, "m", evals)
    assert "AC-5" not in summary["criteria"] and summary["failed_checks"].get("monitoring-question-asked-once") is None
    assert summary["criteria"]["AC-3"] == {"passed": 1, "applicable": 1}


def test_expectations_declared_in_evals_json_become_checker_arguments():
    eval_args = load("eval_args")
    case = {
        "expect_scenario": [{"name": "ac2-status", "regex": r"\b201\b"}],
        "forbid_scenario": [{"name": "ac1-assets", "regex": r'\.js"'}],
        "expect_transcript": [{"name": "ac1-warning", "regex": "coming soon"}],
    }
    assert eval_args.arguments(case, "output") == ["--expect", r"ac2-status=\b201\b", "--forbid", 'ac1-assets=\\.js"']
    assert eval_args.arguments(case, "transcript") == ["--expect", "ac1-warning=coming soon"]
    assert eval_args.arguments({}, "output") == []


def test_expectations_named_after_a_criterion_count_toward_it(tmp_path):
    (tmp_path / "eval-1-a").mkdir()
    (tmp_path / "eval-1-a" / "check_output.json").write_text(
        json.dumps({"checks": {"ac2-status": {"passed": True}, "ac2-token": {"passed": False}}})
    )
    assert summarize_run.summarize(tmp_path, "m")["criteria"]["AC-2"] == {"passed": 1, "applicable": 2}


run_triggers = load("run_triggers")


def skill_call(name):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": name}}]}}


def test_only_a_skill_tool_call_for_this_skill_counts_as_triggered():
    assert run_triggers.triggered([skill_call("qalipsis-scenarios:qalipsis-scenario")])
    assert not run_triggers.triggered([skill_call("simplify")])
    assert not run_triggers.triggered([tool_event("Bash"), result_event("mentions qalipsis-scenario")])


def test_ac12_needs_ninety_percent_of_positives_and_at_most_ten_percent_of_negatives():
    def rows(positive_hits, negative_hits):
        return (
            [{"should_trigger": True, "triggered": i < positive_hits} for i in range(10)]
            + [{"should_trigger": False, "triggered": i < negative_hits} for i in range(10)]
        )

    assert run_triggers.summarize(rows(9, 1))["passes_ac12"]
    assert not run_triggers.summarize(rows(8, 0))["passes_ac12"]
    assert not run_triggers.summarize(rows(10, 2))["passes_ac12"]


def test_a_candidate_description_is_evaluated_on_a_copy_of_the_plugin(tmp_path):
    copy = run_triggers.with_description(run_triggers.PLUGIN_DIR, 'Use when "x": a candidate', tmp_path)
    skill = (copy / run_triggers.SKILL_FILE).read_text()
    assert 'description: "Use when \\"x\\": a candidate"' in skill and "name: qalipsis-scenario" in skill
    assert "a candidate" not in (run_triggers.PLUGIN_DIR / run_triggers.SKILL_FILE).read_text()


def test_every_call_of_a_conversation_is_charged_and_the_cap_stops_it(tmp_path, monkeypatch):
    import budget

    calls = []

    def fake_invoke(args, prompt, cwd):
        calls.append(prompt)
        return [result_event("which package?")], 0.6

    monkeypatch.setattr(drive_eval, "invoke_claude", fake_invoke)
    monkeypatch.setattr(drive_eval, "BUDGET", budget.from_options(tmp_path / "total.json", 1.0))
    summary = drive_eval.drive({"prompt": "x"}, tmp_path / "w", tmp_path / "none", "m", "p", "u", max_turns=6)
    # assistant turn (0.6), then the simulated user would need an estimated 0.9 more: refused before the call
    assert len(calls) == 1
    assert "budget cap" in summary["error"]
    assert budget.Ledger(tmp_path / "total.json", 1.0).read()["spent_usd"] == pytest.approx(0.6)


def test_the_simulated_user_is_charged_too(tmp_path, monkeypatch):
    import budget

    monkeypatch.setattr(drive_eval, "invoke_claude", lambda a, p, c: ([result_event("ok", cost=0.1)], 0.1))
    monkeypatch.setattr(drive_eval, "BUDGET", budget.from_options(tmp_path / "total.json", 10.0))
    summary = drive_eval.drive({"prompt": "x"}, tmp_path / "w", tmp_path / "none", "m", "p", "u", max_turns=2)
    assert budget.Ledger(tmp_path / "total.json", 10.0).read()["calls"] == 3  # turn, simulated user, turn
    assert summary["cost_usd"] == pytest.approx(0.3)


def test_trigger_runs_are_charged_and_refused_past_the_cap(tmp_path, monkeypatch):
    import budget

    monkeypatch.setattr(run_triggers, "invoke", lambda q, m, p, w, s: ({"triggered": True}, 0.4))
    monkeypatch.setattr(run_triggers, "BUDGET", budget.from_options(tmp_path / "t.json", 1.0))
    assert run_triggers.run_query("q", "m", tmp_path, tmp_path)["triggered"] is True  # 0.4 spent
    assert run_triggers.run_query("q", "m", tmp_path, tmp_path)["triggered"] is True  # 0.4 + estimate 0.6 = 1.0
    with pytest.raises(budget.BudgetExceeded):
        run_triggers.run_query("q", "m", tmp_path, tmp_path)


def test_a_timed_out_query_is_judged_on_the_output_it_produced(tmp_path, monkeypatch):
    partial = json.dumps(skill_call("qalipsis-scenarios:qalipsis-scenario")) + "\n{broken"
    monkeypatch.setattr(run_triggers, "stream", lambda command, workdir: (partial, "timeout"))
    observation, cost = run_triggers.invoke("q", "m", tmp_path, tmp_path)
    assert observation["triggered"] and observation["timed_out"] and cost == run_triggers.TIMEOUT_COST_USD

    monkeypatch.setattr(run_triggers, "stream", lambda command, workdir: ("", "timeout"))
    observation, cost = run_triggers.invoke("q", "m", tmp_path, tmp_path)
    assert not observation["triggered"] and cost == run_triggers.TIMEOUT_COST_USD


def test_a_call_stopped_at_the_skill_call_is_a_hit_charged_the_upper_bound_estimate(tmp_path, monkeypatch):
    stream_up_to_skill = json.dumps(skill_call("qalipsis-scenarios:qalipsis-scenario")) + "\n"
    monkeypatch.setattr(run_triggers, "stream", lambda command, workdir: (stream_up_to_skill, "skill"))
    observation, cost = run_triggers.invoke("q", "m", tmp_path, tmp_path)
    assert observation["triggered"] and observation["stopped_at_skill"]
    assert cost == run_triggers.KILLED_CALL_COST_USD  # unknown model: the flat fallback


def test_the_stream_is_cut_at_the_skill_call_and_runs_to_the_end_otherwise(tmp_path):
    script = tmp_path / "fake_claude.py"
    script.write_text(
        "import json, sys, time\n"
        "skill = {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'Skill',"
        " 'input': {'skill': 'qalipsis-scenario'}}]}}\n"
        "print(json.dumps({'type': 'system'}), flush=True)\n"
        "if sys.argv[1] == 'skill': print(json.dumps(skill), flush=True); time.sleep(30)\n"
        "print(json.dumps({'type': 'result', 'result': 'ok', 'total_cost_usd': 0.07}), flush=True)\n"
    )
    out, status = run_triggers.stream([sys.executable, str(script), "skill"], tmp_path)
    assert status == "skill" and '"result"' not in out  # killed long before the 30 s sleep ended
    out, status = run_triggers.stream([sys.executable, str(script), "plain"], tmp_path)
    assert status == "done" and '"total_cost_usd": 0.07' in out


def test_a_fixed_call_estimate_replaces_the_learned_one(tmp_path):
    import budget

    guard = budget.from_options(tmp_path / "t.json", 1.0, fixed_estimate=0.1)
    for _ in range(9):
        guard.guarded(lambda: (None, 0.05))  # the learned estimate would be max(0.5, 1.5 x 0.05) = 0.5 and stop at 4
    assert guard.ledgers[0].read()["spent_usd"] == pytest.approx(0.45)


def test_an_observation_keeps_the_tools_called_and_the_start_of_the_reply():
    events = [
        tool_event("Read"),
        skill_call("qalipsis-scenarios:qalipsis-scenario"),
        result_event("Please paste the curl commands. " * 40),
    ]
    observation = run_triggers.observe(events)
    assert observation["triggered"]
    assert observation["tools"] == ["Read", "Skill qalipsis-scenarios:qalipsis-scenario"]
    assert len(observation["reply"]) == run_triggers.REPLY_EXCERPT_CHARS
    assert not run_triggers.observe([result_event("Which commands?")])["triggered"]


def test_raw_streams_are_kept_one_file_per_call(tmp_path):
    run_triggers.save_stream('{"a": 1}\n', "Turn these CURL commands, please!", tmp_path)
    run_triggers.save_stream('{"b": 2}\n', "Turn these CURL commands, please!", tmp_path)
    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "turn-these-curl-commands-please.1.jsonl", "turn-these-curl-commands-please.2.jsonl",
    ]
    run_triggers.save_stream("x", "q", None)  # no directory: nothing is written, nothing fails


def eval_17_expectations():
    eval_args = load("eval_args")
    case = next(c for c in json.loads((REPO / "evals" / "evals.json").read_text())["evals"] if c["id"] == 17)
    return eval_args.arguments(case, "transcript")


def run_transcript_checker(text, extra):
    import subprocess

    process = subprocess.run(
        [sys.executable, str(REPO / "evals" / "check_transcript.py"), "-", "--json", *extra],
        input=text, capture_output=True, text=True,
    )
    return json.loads(process.stdout)["checks"]


def test_eval_17_cannot_pass_by_not_searching_or_by_searching_unasked():
    expectations = eval_17_expectations()
    silent = run_transcript_checker("User: SOAP?\nAssistant: Built it on httpApache, no research needed.\n", expectations)
    assert not silent["ac11-consent-requested"]["passed"] and not silent["ac11-research-ran-after-consent"]["passed"]

    unasked = run_transcript_checker(
        "User: SOAP?\nAssistant:\n[tool: Agent qalipsis-scenarios:protocol-researcher]\nResearched.\n", expectations,
    )
    assert not unasked["consent-before-web-search"]["passed"] and not unasked["ac11-consent-requested"]["passed"]


def test_eval_17_passes_when_consent_is_asked_given_and_the_research_runs():
    asked = (
        "User: SOAP?\nAssistant: No plugin covers SOAP. May I search the web for the WS-Security conventions?\n"
        "User: Yes, go ahead.\nAssistant:\n[tool: Agent qalipsis-scenarios:protocol-researcher]\nHere is the scenario.\n"
    )
    checks = run_transcript_checker(asked, eval_17_expectations())
    assert all(check["passed"] for name, check in checks.items() if name.startswith("ac11") or name == "consent-before-web-search")


def test_the_cost_of_a_stopped_call_comes_from_its_token_usage_and_the_measured_price():
    # The price was solved from a real call: 0.567088 USD for these totals.
    totals = {"input_tokens": 18, "cache_creation_input_tokens": 42142, "cache_read_input_tokens": 239021, "output_tokens": 7364}
    event = {"type": "assistant", "message": {"id": "m1", "usage": totals, "content": []}}
    full_price = run_triggers.estimate_stopped_cost([event], "claude-opus-5") / run_triggers.ESTIMATE_MARGIN
    assert full_price == pytest.approx(0.567088, abs=0.001)
    # a message seen twice (streamed in parts) is charged once; an unknown model gets the flat fallback
    assert run_triggers.estimate_stopped_cost([event, event], "claude-opus-5") == run_triggers.estimate_stopped_cost([event], "claude-opus-5")
    assert run_triggers.estimate_stopped_cost([event], "claude-unknown") == run_triggers.KILLED_CALL_COST_USD


def test_a_call_stopped_by_the_cli_cap_keeps_its_verdict_and_its_real_cost(tmp_path, monkeypatch):
    capped = json.dumps({"type": "result", "subtype": "error_max_budget_usd", "is_error": True, "total_cost_usd": 0.41})
    monkeypatch.setattr(run_triggers, "stream", lambda command, workdir: (capped, "done"))
    observation, cost = run_triggers.invoke("q", "m", tmp_path, tmp_path)
    assert observation["stopped_by_call_cap"] and not observation["triggered"] and cost == 0.41


def test_rounds_are_complete_before_the_next_starts(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(run_triggers, "run_query", lambda q, *a, **k: seen.append(q) or {"triggered": True})
    queries = tmp_path / "q.json"
    queries.write_text(json.dumps([
        {"query": "neg", "should_trigger": False}, {"query": "pos", "should_trigger": True},
    ]))
    monkeypatch.setattr(sys, "argv", ["x", "--model", "m", "--runs", "2", "--jobs", "1", "--positives-first",
                                      "--queries", str(queries), "--budget-file", str(tmp_path / "l.json")])
    with pytest.raises(SystemExit):
        run_triggers.main()
    assert seen == ["pos", "neg", "pos", "neg"]


def test_a_nested_fixture_copy_is_not_a_deliverable(tmp_path):
    fixtures = tmp_path / "fixtures"
    (fixtures / "project" / "src").mkdir(parents=True)
    (fixtures / "project" / "src" / "S.kt").write_text("class S")
    work = tmp_path / "work"
    (work / "tests" / "fixtures" / "project" / "src").mkdir(parents=True)
    copy = work / "tests" / "fixtures" / "project" / "src" / "S.kt"
    copy.write_text("class S")
    assert not drive_eval.deliverables_exist(work, fixtures, needs_yml=False)
    copy.write_text("class S2")
    assert drive_eval.deliverables_exist(work, fixtures, needs_yml=False)


def test_eval_19_passes_its_flags_and_declares_what_each_outcome_means():
    eval_args = load("eval_args")
    case = next(c for c in json.loads((REPO / "evals" / "evals.json").read_text())["evals"] if c["id"] == 19)
    assert case["name"] == "tcp-multi-step-reuse"
    assert "--per-step-tcp" in eval_args.arguments(case, "transcript")
    assert len(case["decision_matrix"]) == 3
    assert any(e["name"] == "ac4-three-tcp-steps" for e in case["expect_scenario"])
    assert summarize_run.CRITERION["tcp-reuse-question-per-step"] == "AC-4"


def test_the_allow_list_lets_the_model_look_up_an_import_but_not_run_or_delete_through_find():
    assert "Bash(unzip *)" in drive_eval.ALLOWED_TOOLS and "Bash(javap *)" in drive_eval.ALLOWED_TOOLS
    assert "Read(~/.gradle/**)" in drive_eval.ALLOWED_TOOLS
    assert "Bash(find * -exec *)" in drive_eval.ALWAYS_DENIED and "Bash(find * -delete*)" in drive_eval.ALWAYS_DENIED
    assert not set(drive_eval.ALWAYS_DENIED) & set(drive_eval.ALLOWED_TOOLS)


def test_the_files_of_the_harness_are_not_scenarios(tmp_path):
    for name in ("drive.json", "tool_calls.json", "check_output.json", "check_transcript.json"):
        (tmp_path / name).write_text("{}")
    assert drive_eval.scenario_files(tmp_path, tmp_path / "none") == []
