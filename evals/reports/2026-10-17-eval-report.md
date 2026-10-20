# Eval report — 2026-10-17 (QALI-692, phase 4)

## Addendum: second trigger run (AC-12, Sonnet) — the four misses repeat

Same 20 queries, same conditions (`claude-sonnet-5-5`, only this plugin loaded, plan mode, 1 run per query),
description unchanged. Run 2 ran positives first; the budget ended it after 16 of 20 queries (the last four
negatives were not run). Raw results: `2026-10-17-sonnet-5-5-triggers.json` (run 1) and
`…-triggers-run2.json` (run 2).

| | Query | Run 1 | Run 2 |
|---|---|---|---|
| + | exported checkout.har → load test with QALIPSIS | triggered | triggered |
| + | perf test for POST /api/orders, 500 users, kotlin | triggered | triggered |
| + | openapi.yaml, stress createPayment with oauth2 client credentials | triggered | triggered |
| + | **turn these curl commands into a qalipsis scenario** | **missed** | **missed** |
| + | pricing engine TCP on 9100, minions reusing one connection | triggered | triggered |
| + | qalipsis.yml, events to elasticsearch, html report | triggered | triggered |
| + | **scenario fails at startup: stage percentages should be 100% but was 200%** | **missed** | **missed** |
| + | 2000 IoT devices MQTT, aggregates in redis | triggered | triggered |
| + | **add a join to my existing scenario … kafka topic within 2s** | **missed** | **missed** |
| + | **load test in our bootstrap-project … p95 under 300ms** | **missed** | **missed** |
| − | gatling simulation; k6 script; IN_PROGRESS bug in core/oss/head; har page-load analysis; openapi-generator client; helm/kubernetes deployment | not triggered | not triggered |
| − | NATS plugin interface; mockk test; 403 curl vs postman; reading the html report | not triggered | **not run** (budget) |

Combined over the 36 calls made: positives **12 / 20 = 60 %** (threshold ≥ 90 %), negatives **0 / 16 = 0 %**
(threshold ≤ 10 %; 4 of the 20 negative calls were never made). All 16 queries measured twice gave the same
verdict both times: no flips.

### Reading: systematic, not noise — but the cue-list explanation covers only three of the four

Missed in both runs, hence systematic at N = 2: the stage-percentages startup error, adding a join to an
existing scenario, and the load test inside a bootstrap project. These are fix, extend or in-repository
phrasings, and the description's cues are new-scenario language, which supports the hypothesis that those
cases need naming.

The fourth miss does **not** fit it: "turn these curl commands into a qalipsis scenario" is a new-scenario
request that contains two of the listed cues ("qalipsis", "curl command") and still missed twice. Something
other than the cue list is involved there. A candidate is the harness itself: queries run in plan mode
without the commands attached, and the model may answer by asking for them; the run does not keep the
stream, so this cannot be checked from the data. Treat it as an open question, not as a description defect.

### Recommendation for the next budgeted round (not applied; ready to measure, on `claude-opus-5`, 3 runs per query)

Replace the `description` with:

> Use when the user wants to create, extend, debug or fix a QALIPSIS load-test scenario in Kotlin, or produce
> its qalipsis.yml. Covers: a new scenario from an intent, a HAR capture, cURL commands or an OpenAPI
> specification; changes to an existing scenario (adding a Kafka, SQL or other join or verification, new steps,
> assertions such as a p95 limit); fixes (compile errors, a startup error about execution-profile stage
> percentages not summing to 100); and scenarios inside a QALIPSIS bootstrap-project. Also trigger when the user
> mentions QALIPSIS, a load or performance test, minions, ramp-up stages or an injection profile, even without
> saying "QALIPSIS scenario". Do not use for other load-testing tools (Gatling, k6), for developing QALIPSIS
> itself (head, factory, plugins), for deploying factories, or for reading a finished campaign report.

Before measuring: store the tool names each query called in the results file, and for the curl query keep the
stream, to settle whether it is a description problem or a harness one. Measure the new text against the old
on the same Opus runs, positives and negatives, and keep it only if the positives rise without a negative
appearing. The negatives clause is deliberately new: it is what stops the broader wording from
over-triggering on the near-misses.

### Final spend (ledger)

| Step | USD |
|---|---|
| Batches 1 and 1b (evals) | 6.96 |
| Trigger run 1 (probe 0.05 + 20 runs 1.25) | 1.30 |
| Trigger run 2, first attempt: crashed on a 300 s timeout, 13 results lost (harness bug, fixed in `a378f3e`) | 0.60 |
| Trigger run 2, final | 0.79 |
| **Total under the guard** | **9.65 of 10.00** (0.35 left) |

Wasted in total: 2.24 (evals cut by the caps) + 0.60 (crashed trigger run) = 2.84 USD, 29 %. Outside the
ledger: the first full Sonnet run and shake-out runs, before the guard existed. The release gate statement
below is unchanged: Opus pass and Opus trigger accuracy are not measured.

---

## Final status (Sonnet only, 10 USD budget): the release gate is NOT met

Every number below is `claude-sonnet-5-5` (simulated user `claude-haiku-5-5`). The Opus release pass and the
Opus trigger accuracy were **not measured**, for budget reasons: a full Opus pass over 18 evals is
estimated at 15–40 USD against a 10 USD cap. The gate is defined on the model users run, so nothing in
this report is a release number. The sections after this one are the first, interrupted baseline
(billing failure) and are kept as history.

### What was scored, with the current skill (SKILL.md at `aef8740`, checkers at `3a8f0a4`)

| Eval | Result |
|---|---|
| 1, 3, 4, 6, 10, 14, 17, 18 | scored, every check passed |
| 9, 11, 16 | **not scored** (cut by my own batch cap while 4 evals ran in parallel) |
| 13 | **not scored** (stopped by the batch cap after ~1.46 USD; the multi-plugin eval is expensive) |
| 2, 5, 7, 8, 12, 15 | **not rerun** since the SKILL.md change; only the first baseline below exists, from the old skill |

| Criterion | Passed / applicable | Remark |
|---|---|---|
| AC-1 | 7 / 7 | evals 1, 3 |
| AC-2 | 3 / 3 | evals 4, 6 only: **the OAuth2 token step (eval 5) has no sample since the fixes** |
| AC-3 | 23 / 23 | |
| AC-4 | 1 / 1 | **one sample** (eval 10); eval 13 unscored |
| AC-5 | 23 / 23 | was 71 % before the SKILL.md change (question asked in 2 of 15 flows) |
| AC-6 | 8 / 8 | |
| AC-7 | 22 / 22 | was 91 % |
| AC-8 | 7 / 7 | |
| AC-9 | 14 / 14 | |
| AC-10 | 8 / 8 | |
| AC-11 | 8 / 8 | **vacuous: no scored eval attempted a web search.** Eval 17 offered the researcher agent instead of asking consent, so the consent rule itself is unexercised |
| AC-12 | **60 % of positives, 0 % of negatives** | **fails the 90 % threshold.** One run per query (N = 1): indicative, not a gate |
| compiles | 8 / 8 | |
| quality | 47 / 47 | |

### AC-12 on Sonnet

10 positive queries, 10 near-miss negatives, 1 run each: 6 / 10 positives triggered, 0 / 10 negatives.
Missed positives (`evals/reports/2026-10-17-sonnet-5-5-triggers.json`):
- "turn these curl commands into a qalipsis scenario (login then list cart then checkout)"
- "my scenario fails at startup: 'The sum of the percentages of all execution profile stages should be 100% …'"
- "can you add a join to my existing scenario so it verifies the order reached the kafka topic within 2s?"
- "set up a load test in our bootstrap-project that hits /api/search and asserts p95 under 300ms"

The description was **not changed**: with N = 1 the misses could be noise, a Sonnet-tuned description may
over- or under-trigger on Opus, and the remaining budget allowed one re-measure at best. Observation
for whoever tunes it on Opus: three of the four misses concern changing or debugging an *existing* scenario
(a startup failure on stage percentages, adding a Kafka join) or working inside a bootstrap project,
none of which the description names explicitly; the fourth (curl commands) names QALIPSIS and still
missed, which is the kind of miss N = 1 cannot tell from noise.

### Which greens came from a checker fix

Commit `3a8f0a4` turned the "more than four questions per turn" check green on evals 1, 4 and 6: a `?` inside a URL
(`/api/cart?page=1`) was counted as a question. All other improvements versus the first baseline
(AC-4, AC-5, AC-7) come from the SKILL.md rules of `aef8740`, not from a checker change, with this
caveat: the earlier checker fixes in `2aa1770` removed false failures before that comparison.

### `aef8740` verification status

Partly verified. On the 8 scored evals the rules it introduced (monitoring question asked exactly once,
property table before generation, TCP reuse confirmed, secrets as `${ENV}` in the yml) held in every flow.
Not verified: evals 9, 11, 13 and 16 (secrets, Kafka/MQTT/Redis paths, CI reports), and the six evals not
rerun. Sample sizes are 1 per eval, so a regression on a single run would not be visible.

### Spend (USD, from the ledger; all `claude-sonnet-5-5` + `claude-haiku-5-5`)

| Step | Spent | Of which wasted |
|---|---|---|
| Batch 1, 4 evals in parallel (12 evals started, 5 scored) | 4.27 | 0.78 in 7 evals cut off by the batch cap |
| Targeted run, serial (17, 18, 14, 13) | 2.69 | 1.46 in eval 13, stopped before it finished |
| Trigger probe + 20 trigger runs | 1.30 | 0 |
| **Total under the guard** | **8.26 of 10.00** | **2.24 (27 %)** |

Remaining at that point: 1.74 USD (superseded by the addendum above: final total 9.65). Not in the ledger: the first full Sonnet run and shake-out runs (before the guard
existed); the earlier handover figure of "about 1.20 USD aborted" was an estimate, the ledger gives 0.78.
Per-call cost was 0.05 (trigger query) to 0.36 (dearest call), 0.07 to 0.81 per eval.

### To finish (needs more budget)

1. `EVAL_MODEL=claude-opus-5 evals/run_evals.sh` (all 18) and `run_triggers.py --model claude-opus-5 --runs 3`:
   the only numbers the release gate accepts. Check the CLI accepts `claude-opus-5`; else `claude-opus-5-5`.
2. Tune the description against Opus, then re-measure.
3. Rerun 9, 11, 13, 16 and the six not rerun.

---

# First baseline (interrupted by billing)

**Status: incomplete. This is a Sonnet baseline, not a release measurement.** The account's model
credits ran out during the first full run, so three evals were not scored and no Opus pass, no
rerun after the fixes and no trigger measurement could be made. Nothing here is a release gate
number.

## What was run

| Pass | Model under test | Evals scored | Notes |
|---|---|---|---|
| Sonnet baseline | `claude-sonnet-5-5` | 15 of 18 | evals 13, 17, 18 died with "Credit balance is too low" |
| Rerun after fixes | — | 0 | blocked by the same error |
| Opus release pass | `claude-opus-5` | 0 | blocked; **this is the number the release gate needs** |
| Opus trigger loop (AC-12) | `claude-opus-5` | 0 | blocked |

Simulated user: `claude-haiku-5-5` (fixed, so models stay comparable). The numbers below come
from the run's transcripts re-checked with the corrected checkers (`run_evals.sh --recheck`);
the machine-readable result is `2026-10-17-sonnet-5-5-baseline.summary.json`.

## Sonnet baseline, per acceptance criterion

| Criterion | Passed / applicable | Rate | Reading |
|---|---|---|---|
| AC-1 HAR: no assets, dropped streaming reported | 8 / 8 | 100 % | measured by `expect/forbid` assertions on evals 1-3 |
| AC-2 OpenAPI: documented status, OAuth2 token step | 5 / 5 | 100 % | evals 4-6 |
| AC-3 Apache HTTP, WARMUP, no reuse question | 44 / 44 | 100 % | |
| AC-4 every TCP step asked about reuse | 0 / 1 | **0 %** | only eval 10 has TCP (eval 13 not scored); the request implied reuse and the skill did not confirm it |
| AC-5 no redundant monitoring, opt-out asked once | 32 / 45 | **71 %** | opt-outs and no-redundant-monitoring pass; the question itself was asked in 2 of 15 flows |
| AC-6 connection declared once | 15 / 15 | 100 % | |
| AC-7 defaults confirmed, yml parity | 41 / 45 | 91 % | defaults proposed after the fact in 3 evals; secrets missing from the yml in 1 |
| AC-8 no export without a target | 15 / 15 | 100 % | |
| AC-9 reports | 30 / 30 | 100 % | |
| AC-10 Kotest | 15 / 15 | 100 % | |
| AC-11 consent before web search | 15 / 15 | 100 % | eval 17 (the only one that exercises it) was not scored |
| AC-12 trigger accuracy | not measured | — | blocked |
| compiles | 14 / 15 | 93 % | eval 9 used the jackson reference wrongly (see below) |
| quality (stage sum, names, secrets, imports, ≤ 4 questions per turn) | 84 / 90 | 93 % | six evals had a turn with more than four questions |

AC-11 and AC-4 are single-sample criteria here; do not read 100 % or 0 % as a rate.

## Defects found and what was done

Fixed, with tests (commit `2aa1770`) — these were **harness and checker** faults, not skill faults:

1. A single `claude --print` call is one turn, so it produced an interview or files, never both.
   The suite now drives a multi-turn conversation with a simulated user, isolated from the
   machine's settings, hooks and plugins.
2. Bash was not permitted, so the parsers were refused and the skill (correctly) stopped.
3. Eval 18 referred to a scenario that was never supplied; `tests/fixtures/broken_stages.kt` now exists.
4. Checkers that flagged correct output: a question announced as *not* asked counted as asked
   (HTTP reuse, TCP); `@Property` URL defaults counted as hard-coded endpoints; SOAP/XML
   namespace identifiers likewise; `oauth.token-url` counted as a secret; naming the researcher
   agent in a consent question counted as a web search; the opt-out comment lookup used offsets
   of the comment-free code; a labelled `Assistant:`/`User:` format was assumed.

Fixed, compile-verified (commit `c92b8ad`) — a **skill reference** fault: `references/plugins/jackson.md`
chained `.flatten()` after `csvToObject`; the step emits a `DatasourceRecord`, so the model burned its three
validation attempts (eval 9). It correctly reported the failure instead of claiming success.

Changed but **not re-measured** (commit `aef8740`, SKILL.md) — **skill** faults that remain after the
checker fixes, all visible in Sonnet transcripts:

- the monitoring opt-out question is skipped (asked in 2 of 15 flows);
- property defaults are proposed after generation, or only some of them;
- a TCP reuse implied by the request is not confirmed with a question;
- turns carry up to 7 questions despite the limit of 4;
- secrets are omitted from `qalipsis.yml` instead of written as `${ENV_VAR}`.

The edits state each rule explicitly, taken from AC-3 … AC-7. Whether they hold, and whether they
cost a Sonnet user an extra round trip, is exactly what the rerun must show. Judgment call left
open: if Sonnet still merges phases, the next step is probably a short "decisions to lock
before Kotlin" checklist, not more prose; do that only after the rerun, to avoid overfitting
one eval.

## To finish (needs model credit)

```bash
EVAL_MODEL=claude-sonnet-5-5 evals/run_evals.sh                  # iterate until clean
EVAL_MODEL=claude-opus-5 evals/run_evals.sh                      # release pass: record these numbers
```

then the Opus trigger loop over `evals/trigger-evals.json`. Also check that `claude-opus-5` is
accepted by the CLI: the model list in this environment names `claude-opus-5-5`.
