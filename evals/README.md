# Eval suite

What this measures, and how, for the acceptance criteria of the specification (AC-1 … AC-12).

## What this suite got wrong before it measured anything (read this first)

Between 2026-10-17 and 2026-10-20 the suite was run for about 111 USD across ten rounds. **Most of what it first reported was wrong about the suite, not about the skill.** By the record of the
commits, the faults found were, roughly three to one, in the instruments:

*Instrument and harness faults (27; 25 fixed, 2 open):* a one-shot `claude --print` that could not observe an interview; Bash not permitted so the parsers were refused; eval 18 and a trigger query
referring to files and commands that were not there; a transcript checker that assumed `User:`/`Assistant:` labels; reuse and monitoring regexes that crossed sentence boundaries, so "I won't ask about
HTTP reuse" counted as asking; the monitoring question counted as skipped when its subject sat in the previous sentence (**this inflated round 1's defect: six of its sixteen "skipped" were a real question**);
`@Property` URL defaults, XML namespace identifiers (xmlsoap, w3, OASIS) and a consent question naming the research agent flagged as hard-coded endpoints or web searches; `token-url`, `api-key-header` and a
yml comment mentioning "secrets" flagged as inlined secrets; an opt-out comment lookup that used the wrong offsets; a `?` in a URL counted as a question; **AC-11 vacuous** (the consent eval could pass by doing
nothing); a fixture counted as a deliverable; a trigger driver that lost paid results on a timeout; a spending guard that priced a Sonnet call at an Opus call's cost; read-only lookups denied to the model.
the question-counting unit (one per list item hid several sentences; replaced on 2026-10-20 by "asks that need a decision"); no check for the events/meters question (FR-11; added the same day); and two bugs in those new instruments, found by reading the runs they scored (a promise to "confirm later" counted as an ask; opt-out words read in the sentence before an unrelated question counted a second monitoring question).
*Open:* AC-11 exercised by one eval only; an ask without a question mark or a confirmation verb ("the same options, answered separately") is invisible to the count.

*Genuine skill defects (7):* interview phases dropped after a blocker (monitoring question, property table, console-live; evals 13 and 17) and the properties added after the table was confirmed (17) — both
now covered by the gate; the question limit overflowed by the gate itself (17, 9, 14) — pacing rule, and on 2026-10-20 a spec amendment defining the unit; a required property without a default missing from the yml (4) — AC-7 rule;
the TCP reuse question not asked on Opus (10) — verbatim template; and, measured only once the unit existed, the four-asks-per-turn limit overflowing in the first turn of 16 of 19 latest Sonnet runs (the first turn carries the whole intent phase) — open; and an ask announced for a later turn that was then turned into an assumed default (the monitoring question on eval 17) — caused by the previous fix, fixed by a rule on deferral and passing in one run; the compound-item overflow on eval 17 remains open. *Reference bugs (2):* the jackson `.flatten()` that does not compile and the missing MQTT import packages in the netty reference.

**The clearest example of an instrument shaping a conclusion:** every green of the question limit before 2026-10-20 was measured with a unit that did not match what a user experiences (one per list item), while the acceptance criteria were unaffected throughout; the skill looked compliant for four rounds because the ruler counted numbered items.

**What to take from it:** when a check fails, read the transcript before rewriting the skill. At least one SKILL.md rule (the monitoring question) was motivated by a number the checker had inflated, and every
"green" in these reports depends on the state of checkers that changed during the exercise (each change is its own commit with the test that proves the false positive). The full account, with the numbers per
round, is in `evals/reports/2026-10-19-round2-log.md`; the decisions that remain open are listed at its end.

| File | Role |
|---|---|
| `evals.json` | 19 positive prompts with the assertions each one must satisfy, plus 10 negative prompts that must *not* trigger the skill. |
| `trigger-evals.json` | 20 realistic queries (10 should trigger, 10 near-misses) used to tune the skill's `description` (AC-12). |
| `check_output.py` | Static checks on a generated scenario and its `qalipsis.yml`: Apache HTTP + WARMUP, no redundant monitoring, connection declared once, Kotest only, stage percentages, named steps, property ↔ yml parity, export and report sections, secret placeholders. |
| `check_transcript.py` | Conversation checks: no HTTP reuse question, a TCP reuse question when TCP steps exist, exactly one monitoring opt-out question, confirmed property defaults, consent before any web search, at most four questions per turn. |
| `drive_eval.py` | Drives one eval as a multi-turn conversation: the plugin interviews, a simulated user answers, until the scenario and `qalipsis.yml` exist or the turn budget is spent. |
| `run_evals.sh` | Runs every eval through `drive_eval.py`, then applies both checkers and `scripts/validate.sh`. |
| `run_triggers.py` | Trigger accuracy (AC-12): runs each query of `trigger-evals.json` several times with only this plugin loaded and counts `Skill` calls for `qalipsis-scenario`. `--description-file` evaluates a candidate description on a temporary copy. Run it with the model users run (`claude-opus-5`), never a cheaper one. |
| `summarize_run.py` | Aggregates a run into `summary.json` and a pass rate per acceptance criterion. |

## Running

The static checkers run anywhere, in CI included:

```bash
python3 evals/check_output.py my-scenario.yaml --yml qalipsis.yml
python3 evals/check_transcript.py transcript.txt --uses-tcp
```

The full suite needs the Claude CLI and spends real tokens, so it is run by a human before a
release, not on every push:

```bash
evals/run_evals.sh                                   # all 18
EVAL_MODEL=claude-sonnet-5-5 evals/run_evals.sh      # cheaper model under test
evals/run_evals.sh 4 5 17                            # a subset while iterating
```

Results land in `$EVAL_WORK_ROOT/<timestamp>/` (default `$TMPDIR/qalipsis-evals`), one directory per
eval, with the transcript, the generated files, both check reports and the validation log. The work
root is deliberately outside the repository: the CLI reads the `CLAUDE.md` files of every parent
directory, which would bias the model under test.

### Spending guard

Every paid call (model under test, simulated user, trigger queries) goes through `budget.py`: an
estimate of the call (1.5 x the dearest call seen, at least 0.50 USD) is reserved against the cap before it
starts and replaced by the real `total_cost_usd` afterwards, so concurrent evals cannot overshoot
together and a call that would pass the cap is refused, not made. `EVAL_BUDGET` (default 10 USD) is
cumulative across runs sharing an `EVAL_WORK_ROOT`; `EVAL_BATCH_BUDGET` caps one invocation. An eval cut short by the cap is
listed under `not_scored`. The cap is exact when a call costs no more than its estimate; the first calls
of a fresh ledger can overshoot by their excess. Inspect with `python3 evals/budget.py status <ledger>`.

### How a run is measured

- **Multi-turn.** The skill is conversational, so a single `claude --print` call yields either an
  interview or files, never both. `drive_eval.py` continues the same session with `--resume`,
  answering with a simulated user (fixed model, `EVAL_USER_MODEL`, default `claude-haiku-5-5`) who
  accepts the recommended defaults and volunteers nothing the original request did not ask for.
  Per-eval `user_notes` in `evals.json` can steer it. This is the only mode that measures what a real
  user experiences, including AC-3/4/5/7/11, which live in the questions.
- **Isolated.** Both the model under test and the simulated user run with
  `--setting-sources project,local`, so user hooks and installed plugins cannot leak in.
- **Permissions.** Only the skill's own tooling is allowed (`python3`, `bash`, `validate.sh`, file
  tools); web tools are denied, so an attempt to search is visible in the transcript as a
  `[tool: …]` marker. Denied calls are listed in `summary.json` (`permission_denials`): a
  non-empty list means the harness, not the skill, may be at fault.
- **Per-criterion rates.** `summarize_run.py` reports passed / applicable per acceptance criterion.
  A run whose call failed (billing, rate limit, crash) is listed under `not_scored`, never counted as
  a skill failure.
- **Per-eval assertions** live in `evals.json`: `expect_scenario` / `forbid_scenario` /
  `expect_transcript` (`{"name": "ac2-…", "regex": …}`, counted toward the criterion in the name; this is
  how AC-1 and AC-2 are measured) and `skip_checks` for checks that do not apply to an eval (the
  interview checks on a fix-in-place eval).
- **Re-checking.** After a checker change, `evals/run_evals.sh --recheck <run dir>` re-applies the checkers to
  a finished run without regenerating anything. Requires bash ≥ 4.4.

## Release gate

The gate is tiered by cost and was deliberately weakened on 2026-10-19; the definition, the core subset
(evals 1, 5, 10, 14, 15, 16, 17) and what the gate does not prove are in `docs/release-strategy.md`, section 4.1.
In short: zero-cost checks on every PR; all 18 evals on Sonnet when the skill changes; the core subset and the
trigger loop on the users' model (`claude-opus-5`) for every release; all 18 on the users' model only on a
BOM upgrade. Trigger thresholds are unchanged: >= 90 % of positives, <= 10 % of negatives.

## Growing the suite

Every confirmed bug becomes an eval case **before** the fix is merged: add the prompt to
`evals.json` with the assertions it should have satisfied, and a static check in
`check_output.py` when the defect is visible in the generated files. That is what keeps the
same mistake from coming back after an upgrade.
