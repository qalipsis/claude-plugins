#!/usr/bin/env python3
"""A spending guard for the paid parts of the eval suite.

Every `claude` call the harness makes goes through `Budget.guarded`: before the call, an estimate
of its cost is *reserved* against the cap, after it the real `total_cost_usd` replaces the
reservation. A call that would push the (spent + in flight) total past a cap is refused, so
concurrent evals cannot overshoot together.

Two ledgers can apply at once: the cumulative one (`--budget`, default 10 USD, shared by every
run that points at the same file) and an optional per-batch one (`--batch-budget`). Ledgers are
JSON files guarded by `flock`, so the separate `drive_eval.py` processes `run_evals.sh` starts in
parallel share them safely.

The estimate of one call is 1.5 x the most expensive call seen so far **for the same model** (never below
`MIN_ESTIMATE_USD`, which is also the estimate for a model with no sample yet): per-call cost is dominated by
the fixed prompt, so that is a sound upper bound, and a call of another model says nothing about it (an Opus call
of 1.32 USD must not price a Sonnet call that has never cost more than 0.43).
The cap is exact whenever a call costs no more than its estimate; a call dearer than the estimate
(only possible for the first calls, before the maximum is known) overshoots by its excess, times
the number of such calls in flight together.

Usage:
    budget.py status LEDGER [LEDGER …]     # print spent / reserved / cap
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import pathlib
import sys
from dataclasses import dataclass

DEFAULT_CAP_USD = 10.0
MIN_ESTIMATE_USD = 0.5
ESTIMATE_HEADROOM = 1.5


class BudgetExceeded(RuntimeError):
    pass


@dataclass(frozen=True)
class Ledger:
    path: pathlib.Path
    cap_usd: float

    @contextlib.contextmanager
    def locked(self):
        """Yields the ledger's state under an exclusive lock and writes it back on exit."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            handle.seek(0)
            raw = handle.read()
            state = json.loads(raw) if raw.strip() else {}
            state.setdefault("spent_usd", 0.0)
            state.setdefault("reserved_usd", 0.0)
            state.setdefault("max_call_usd", 0.0)  # across models: reporting only, never an estimate
            state.setdefault("max_call_usd_by_model", {})
            state.setdefault("calls", 0)
            yield state
            state["cap_usd"] = self.cap_usd
            handle.seek(0)
            handle.truncate()
            handle.write(json.dumps(state, indent=2) + "\n")
            handle.flush()

    def read(self) -> dict:
        with self.locked() as state:
            return dict(state)


class Budget:
    def __init__(self, *ledgers: Ledger, fixed_estimate: float | None = None):
        self.ledgers = ledgers
        self.fixed_estimate = fixed_estimate  # for a run whose calls are known to be cheap and uniform

    def estimate(self, model: str | None = None) -> float:
        """The reservation for one call of `model`: 1.5 x its dearest call seen, never below the floor."""
        if self.fixed_estimate is not None:
            return self.fixed_estimate
        dearest = max(ledger.read()["max_call_usd_by_model"].get(model, 0.0) for ledger in self.ledgers)
        return max(MIN_ESTIMATE_USD, ESTIMATE_HEADROOM * dearest)

    def reserve(self, amount: float) -> None:
        """Reserves `amount` on every ledger, or on none when any of them would be exceeded."""
        taken: list[Ledger] = []
        try:
            for ledger in self.ledgers:
                with ledger.locked() as state:
                    projected = state["spent_usd"] + state["reserved_usd"] + amount
                    if projected > ledger.cap_usd:
                        raise BudgetExceeded(
                            f"budget cap {ledger.cap_usd:.2f} USD would be exceeded "
                            f"(spent {state['spent_usd']:.2f}, in flight {state['reserved_usd']:.2f}, "
                            f"next call ~{amount:.2f}) — ledger {ledger.path}"
                        )
                    state["reserved_usd"] += amount
                taken.append(ledger)
        except BudgetExceeded:
            for ledger in taken:
                self.release(ledger, amount, 0.0)
            raise

    @staticmethod
    def release(ledger: Ledger, reserved: float, actual: float, model: str | None = None) -> None:
        with ledger.locked() as state:
            state["reserved_usd"] = max(0.0, state["reserved_usd"] - reserved)
            state["spent_usd"] += actual
            state["max_call_usd"] = max(state["max_call_usd"], actual)
            if actual and model:
                by_model = state["max_call_usd_by_model"]
                by_model[model] = max(by_model.get(model, 0.0), actual)
            state["calls"] += 1 if actual else 0

    def settle(self, reserved: float, actual: float, model: str | None = None) -> None:
        for ledger in self.ledgers:
            self.release(ledger, reserved, actual, model)

    def guarded(self, call, model: str | None = None):
        """Runs `call()` (returning (result, cost_usd)) under a reservation; refuses when over the cap."""
        reserved = self.estimate(model)
        self.reserve(reserved)
        cost = 0.0
        try:
            result, cost = call()
            return result
        finally:
            self.settle(reserved, cost, model)

    def summary(self) -> str:
        return " | ".join(
            f"{ledger.path.name}: {state['spent_usd']:.2f} / {ledger.cap_usd:.2f} USD "
            f"(in flight {state['reserved_usd']:.2f}, {state['calls']} calls)"
            for ledger in self.ledgers for state in [ledger.read()]
        )


def from_options(total_file: pathlib.Path, cap: float, batch_file: pathlib.Path | None = None,
                 batch_cap: float | None = None, fixed_estimate: float | None = None) -> Budget:
    ledgers = [Ledger(total_file, cap)]
    if batch_file is not None and batch_cap is not None:
        ledgers.append(Ledger(batch_file, batch_cap))
    return Budget(*ledgers, fixed_estimate=fixed_estimate)


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "status":
        raise SystemExit(__doc__)
    for path in sys.argv[2:]:
        state = json.loads(pathlib.Path(path).read_text())
        print(f"{path}: spent {state['spent_usd']:.2f} USD of {state.get('cap_usd', DEFAULT_CAP_USD):.2f}, "
              f"{state['calls']} calls, most expensive {state['max_call_usd']:.2f}")
