"""Behaviour of evals/budget.py — proven with fake costs, without spending anything."""

import concurrent.futures
import importlib.util
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("budget", REPO / "evals" / "budget.py")
budget = importlib.util.module_from_spec(spec)
sys.modules["budget"] = budget
spec.loader.exec_module(budget)


def make(tmp_path, cap=1.0, batch_cap=None):
    return budget.from_options(tmp_path / "total.json", cap, tmp_path / "batch.json" if batch_cap else None, batch_cap)


def call_costing(cost):
    return lambda: ("result", cost)


def test_the_actual_cost_of_each_call_is_accumulated(tmp_path):
    guard = make(tmp_path, cap=10)
    for cost in (0.3, 0.4):
        assert guard.guarded(call_costing(cost)) == "result"
    state = guard.ledgers[0].read()
    assert state["spent_usd"] == pytest.approx(0.7) and state["calls"] == 2 and state["reserved_usd"] == 0


def test_a_call_that_would_exceed_the_cap_is_refused_and_not_made(tmp_path):
    guard = make(tmp_path, cap=1.0)
    guard.guarded(call_costing(0.8))
    made = []
    with pytest.raises(budget.BudgetExceeded):
        guard.guarded(lambda: made.append(1) or ("x", 0.8))  # estimate = 1.5 x the dearest call so far, far above the 0.2 left
    assert made == []
    assert guard.ledgers[0].read()["spent_usd"] == pytest.approx(0.8)


def test_a_failing_call_releases_its_reservation(tmp_path):
    guard = make(tmp_path)

    def boom():
        raise RuntimeError("crash")

    with pytest.raises(RuntimeError):
        guard.guarded(boom)
    assert guard.ledgers[0].read()["reserved_usd"] == 0


def test_the_batch_cap_refuses_while_the_total_cap_has_room(tmp_path):
    guard = make(tmp_path, cap=10, batch_cap=0.9)
    guard.guarded(call_costing(0.5))
    with pytest.raises(budget.BudgetExceeded):
        guard.guarded(call_costing(0.5))  # 0.5 spent + 0.75 estimate (1.5 x the dearest call) > 0.9
    assert guard.ledgers[0].read()["spent_usd"] == pytest.approx(0.5)
    assert guard.ledgers[0].read()["reserved_usd"] == 0 and guard.ledgers[1].read()["reserved_usd"] == 0


def test_a_refusal_on_the_second_ledger_leaves_nothing_reserved_on_the_first(tmp_path):
    guard = make(tmp_path, cap=10, batch_cap=0.1)
    with pytest.raises(budget.BudgetExceeded):
        guard.guarded(call_costing(0.05))  # the minimum estimate (0.5) already exceeds the 0.1 batch cap
    assert guard.ledgers[0].read()["reserved_usd"] == 0


def test_concurrent_callers_cannot_overshoot_the_cap_together(tmp_path):
    guard = make(tmp_path, cap=1.0)
    outcomes = []

    def attempt(_):
        try:
            guard.guarded(call_costing(0.3))
            outcomes.append("ok")
        except budget.BudgetExceeded:
            outcomes.append("refused")

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        list(pool.map(attempt, range(8)))
    assert guard.ledgers[0].read()["spent_usd"] <= 1.0
    assert "refused" in outcomes and outcomes.count("ok") >= 1


def test_the_cumulative_ledger_survives_across_runs(tmp_path):
    make(tmp_path, cap=1.0).guarded(call_costing(0.6))
    again = make(tmp_path, cap=1.0)
    with pytest.raises(budget.BudgetExceeded):
        again.guarded(call_costing(0.6))


def ledger_after_round_three(tmp_path):
    """The state that refused a run: 5.81 of 7.00 spent, the dearest call an Opus call of 1.32 USD."""
    guard = make(tmp_path, cap=7.0)
    with guard.ledgers[0].locked() as state:
        state.update(spent_usd=5.81, max_call_usd=1.32, max_call_usd_by_model={"claude-opus-5": 1.32, "claude-sonnet-5-5": 0.43}, calls=38)
    return guard


def test_an_opus_call_does_not_price_a_sonnet_call(tmp_path):
    guard = ledger_after_round_three(tmp_path)
    assert guard.estimate("claude-opus-5") == pytest.approx(1.98)
    assert guard.estimate("claude-sonnet-5-5") == pytest.approx(0.645)  # 1.5 x its own 0.43, not 1.5 x 1.32


def test_a_sonnet_call_is_allowed_with_1_19_left_and_an_opus_call_is_not(tmp_path):
    guard = ledger_after_round_three(tmp_path)
    assert guard.guarded(call_costing(0.40), "claude-sonnet-5-5") == "result"
    with pytest.raises(budget.BudgetExceeded):
        guard.guarded(call_costing(0.40), "claude-opus-5")  # 5.81 + 0.40 + 1.98 > 7.00


def test_the_estimate_of_a_model_is_1_5_times_its_own_dearest_call_above_the_floor(tmp_path):
    guard = make(tmp_path, cap=100)
    guard.guarded(call_costing(0.43), "claude-sonnet-5-5")
    guard.guarded(call_costing(1.32), "claude-opus-5")
    assert guard.estimate("claude-sonnet-5-5") == pytest.approx(0.645)
    assert guard.estimate("claude-opus-5") == pytest.approx(1.98)
    assert guard.estimate("claude-haiku-5-5") == budget.MIN_ESTIMATE_USD


def test_a_ledger_written_before_the_per_model_estimate_gives_the_floor_for_every_model(tmp_path):
    (tmp_path / "total.json").write_text('{"spent_usd": 5.81, "reserved_usd": 0.0, "max_call_usd": 1.32, "calls": 38}')
    guard = make(tmp_path, cap=7.0)
    assert guard.estimate("claude-sonnet-5-5") == budget.MIN_ESTIMATE_USD
    assert guard.estimate("claude-opus-5") == budget.MIN_ESTIMATE_USD  # no per-model sample either: documented floor
    assert guard.guarded(call_costing(0.3), "claude-sonnet-5-5") == "result"


def test_the_model_of_the_call_reaches_the_guard(tmp_path, monkeypatch):
    drive_eval = load("drive_eval")
    guard = make(tmp_path, cap=100)
    monkeypatch.setattr(drive_eval, "BUDGET", guard)
    monkeypatch.setattr(drive_eval, "invoke_claude", lambda a, p, c: ([], 0.3))
    drive_eval.run_claude(["--model", "claude-sonnet-5-5", "--x"], "prompt", tmp_path)
    assert guard.ledgers[0].read()["max_call_usd_by_model"] == {"claude-sonnet-5-5": 0.3}


def load(name):
    sys.path.insert(0, str(REPO / "evals"))
    spec_ = importlib.util.spec_from_file_location(name, REPO / "evals" / f"{name}.py")
    module = importlib.util.module_from_spec(spec_)
    sys.modules[name] = module
    spec_.loader.exec_module(module)
    return module
