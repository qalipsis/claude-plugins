# QALIPSIS Scenario Plugin — Deployment & Update Strategy

**Companion to:** `qalipsis-plugin-spec.md` (v0.3), `qalipsis-plugin-plan.md`
**Date:** 2026-10-16
**Edition:** OSS only

---

## 1. Principles

1. **The plugin follows QALIPSIS.** Every plugin release targets exactly one QALIPSIS BOM version, and generated scenarios must load with it (`--validate`).
2. **Upgrades are deliberate.** QALIPSIS upgrades are triggered manually by the team. Tooling prepares the upgrade, evals decide whether it is good enough, and a human approves each release.
3. **Single source of truth.** Reference files are generated from the QALIPSIS `.adoc` documentation and examples, never edited by hand in two places.
4. **Users can stay behind.** Users pinned to an older QALIPSIS version keep a working plugin version.

## 2. Distribution channels

| Channel | Visibility | Audience | Content |
|---|---|---|---|
| **stable** | **Public** GitHub marketplace repo | Everyone | Released versions only |
| **next** | **Private** marketplace repo | AERIS internal team only | Unreleased builds, RC-based builds, experiments |

Both channels are built from one source repository. There is a single edition (OSS), so there are no edition flags.

## 3. Versioning

### 3.1 Scheme
`MAJOR.MINOR.PATCH+bom<QALIPSIS BOM version>`, for example `2.0.0+bom0.19.a`.

The build metadata states which BOM the plugin was validated against, so the compatibility is visible from the version string alone.

| Change | Bump |
|---|---|
| Upgrade to a new QALIPSIS BOM | MINOR (MAJOR if the workflow breaks); build metadata updated |
| Workflow change in SKILL.md (new phase, new mandatory rule) | MINOR |
| Reference fixes, typo, example tweak, description tuning | PATCH |
| Step-graph JSON schema change that breaks compatibility | MAJOR |

If the marketplace tooling turns out to strip or reject build metadata, the fallback is a pre-release-free form such as `1.0.0` together with a `qalipsisBom` field in `plugin.json` and the README. The rule stays the same: the BOM is visible on every release.

### 3.2 Compatibility matrix
`COMPATIBILITY.md` and the README:

| Plugin | QALIPSIS BOM | Status |
|---|---|---|
| 2.x | 0.19.a | current |
| 1.x | 0.18.f | previous |

Two QALIPSIS lines are supported at the same time: the current one and the previous one.

### 3.3 Support window
A maintenance line receives critical fixes **until the next QALIPSIS minor release + 6 months**.

## 4. Upgrade and release pipeline

```
Team decides to upgrade QALIPSIS (manual)
        │
        ▼
[1] Sync job (manually dispatched GitHub Action, input: BOM version)
    - pull .adoc docs + examples at the matching tag
    - regenerate references/plugins/*.md (incl. `exports:` front matter),
      dsl-core.md, reports.md, qalipsis-yml.md
    - bump the BOM in templates/validation-project
    - open a PR "upgrade: QALIPSIS <version>"
        │
        ▼
[2] CI on the PR
    - script unit tests (HAR, cURL, OpenAPI parsers, exporter discovery, schema)
    - regenerate references/scenario.schema.json (tools/refresh_schema.sh)
    - load every examples/*.yaml with --validate, compile every examples/*.kt
    - tier T0 and, when the skill changed, tier T1 (§4.1); T2 and T3 run before the release is approved
    - diff report: changed step signatures, new/removed plugins,
      new/removed exporters and report publishers
        │
        ▼
[3] Publish to next (private) automatically on merge
    - internal team dogfoods it on real scenarios
        │
        ▼
[4] Human approval → tag MAJOR.MINOR.PATCH+bom<version>
        │
        ▼
[5] Publish to stable (public)
    - update marketplace.json
    - publish the GitHub release with notes + compatibility row
```

Plugin-only changes (workflow, prompts, scripts) skip step 1 and enter at step 2.

### 4.1 Release gates (tiered, weakened deliberately on 2026-10-19)

**Why this section changed, by whom and on what basis.** The previous gate required the full 18-eval suite on the model users run
plus the trigger loop. Round 2 of the evaluation (2026-10-19, `evals/reports/2026-10-19-round2-log.md`) measured what that costs:
an Opus eval costs 1.5 – 2.6 USD (mean about 2.0), so 18 evals cost about 27 – 47 USD (about 36), and the Opus trigger loop
(20 queries x 3 runs) about 10 USD: **about 46 USD per release**. A gate that expensive gets skipped, and a skipped gate is worse
than a cheaper one that holds. The tiered gate below was therefore chosen **deliberately** by Eric Jesse (decision relayed through
the QALIPSIS coordination session on 2026-10-19), drafted by the evaluation session. It is a weaker gate than before and says
so in the last paragraph of this section.

Costs below are from measurements (Sonnet eval 0.57 – 0.81, eval 13 about 1.5 – 2.5; Opus eval 1.5 – 2.6; Opus trigger call about
0.17 on average with the call stopped at the skill call). Re-measure them when the model or the plugin changes size.

| Tier | When | What | Cost (USD) | Blocks release |
|---|---|---|---|---|
| T0 | every PR and release | static checkers on the three bundled examples, example verification with the target BOM (`--validate`, Kotlin compilation), `tools/lint_plugin.py`, the full unit-test suite, secret scan | 0 | yes |
| T1 | every PR that touches `SKILL.md`, references, templates or scripts (run first: cheap, it finds most defects) | all 19 evals on the cheap model (`claude-sonnet-5-5`), pass rate recorded per acceptance criterion | 13 – 17 | no criterion may fall below the previous release's rate |
| T2 | every release | the **core subset** on the users' model (`claude-opus-5`), one run each; a failing eval is rerun once and blocks if it fails twice | 12 – 15 | yes |
| T3 | every release | AC-12 trigger loop on the users' model, 20 queries x 3 runs, seeded project, thresholds unchanged: >= 90 % of positives, <= 10 % of negatives | about 10 | yes |
| T4 | only on a QALIPSIS BOM upgrade | all 19 evals on the users' model | 30 – 51 | yes |

**Eval 19 (`tcp-multi-step-reuse`, added 2026-10-19) is in T1 and T4 and deliberately not in the T2 core.** It exercises AC-4 for a scenario with
three TCP steps, where the per-step reuse question and the limit of four questions per turn can collide; eval 10 already carries AC-4 for the
single-step shape in T2. Estimated cost, from the measured eval 10 figures (Sonnet 0.95 – 1.48, Opus 2.4 – 2.6) scaled for a longer journey:
about 1.3 – 2.0 USD on Sonnet and 3 – 4 USD on Opus. **It has been run once, on Sonnet (2026-10-19): 24 / 24 checks, 0.75 USD, in 6 turns, with the questions spread over turns; it has not been run on Opus**, so its Opus cost and pass rate are estimates. Once the question-count tension is decided (round-2 log), it may move into T2.

Order matters for cost: run T0, then T1, then T2 and T3, and **stop at the first failing tier**. A defect found on Sonnet costs 12 – 15 USD
to find; the same defect found by T2 costs 12 – 15 more. Round 2 is the example: nearly every defect in the skill showed on the cheap
model before the expensive one was bought.

**Typical cost.** A release that changes the skill: T1 + T2 + T3 = 35 – 42 USD, about 9 – 24 % below the old gate (about 46) and, more
importantly, ordered so that failures end the spend early. A release without skill changes (packaging, marketplace metadata): T0
and T3 only, about 10 USD. A BOM upgrade adds T4. This is not "cheap": it is the cheapest gate that still touches every criterion on
the model users run.

**The core subset (T2), evaluated criterion by criterion.** Chosen so that every acceptance criterion is asserted by at least one
eval, using the assertions of `evals/evals.json`:

| Eval | Why it is in the core | Criteria it carries |
|---|---|---|
| 1 `har-spa-login` | the only HAR eval that also asserts the default report publication; dropped WebSocket/SSE entries, static assets | AC-1, AC-3, AC-6, AC-7, AC-9, AC-10 |
| 5 `openapi-oauth2` | the OAuth2 token step and the documented status; the hardest of the three OpenAPI evals | AC-2, AC-3, AC-7, AC-10 |
| 10 `tcp-reuse` | the only eval with a TCP step; AC-4 failed on Opus and is the criterion at most risk | AC-4, AC-6, AC-7, AC-10 |
| 14 `monitoring-opt-out` | the only eval with an explicit opt-out, i.e. the comment rule and the once-only question | AC-5, AC-7, AC-10 |
| 15 `exporters-and-tags` | the only eval that configures exporters, i.e. the non-empty branch of AC-8 | AC-3, AC-7, AC-8, AC-10 |
| 16 `reports-ci` | the non-default report publication (live console off for CI) | AC-3, AC-7, AC-9 (non-default branch), AC-10 |
| 17 `unsupported-protocol` | the only eval that can exercise consent before a web search | AC-3, AC-7, AC-10, AC-11 |

Seven evals, about 12 – 15 USD on Opus from the measured per-eval costs. AC-12 is carried by T3. AC-5's once-only question and
AC-6, AC-7 and AC-10 are checked in every eval, so they are covered several times; AC-4 and AC-11 each rest on a single eval and a
single run per release.

**What this gate does NOT prove.**
- **That every eval passes on the model users run.** Twelve of the 19 evals (2, 3, 4, 6, 7, 8, 9, 11, 12, 13, 18, 19) run only on Sonnet
  in an ordinary release. A regression that only Opus shows, in one of those flows, is not caught until a BOM upgrade runs T4. In
  round 2 the models behaved differently on the same skill (AC-4 passed on Sonnet and failed on Opus; the trigger rates differed by 40
  points), so this is a real gap and not a formality.
- **Anything beyond one run per eval.** Each core eval is one sample; AC-4 and AC-11 each hang on one conversation per release.
- **Trigger accuracy outside a QALIPSIS project.** The trigger loop runs in a seeded project; positives have never been measured with an
  empty working directory (`evals/candidates/README.md`).
- **That the simulated user is representative.** One fixed cheap model plays the user for every eval.

Plugin-only changes still need T0 and, when they touch the skill, T1; they do not need a BOM upgrade.

**Other release conditions (unchanged):**
- The build has been on `next` for at least one working day without a blocking issue.
- No secrets are present in the packaged files (scan step).

**Status of the gate (end of the campaign, 2026-10-20): the acceptance criteria were met on 2026-10-19 (T0 to T3), the question limit is NOT met and its state across the suite is UNKNOWN, AC-5 (the monitoring question) held on the latest run of eval 17 after a defect was
found and fixed (deferral turned into an assumption; fixed by `7b2fe93`, passed in one run), and T4 was not run. The campaign stopped by decision (Eric), not by budget; the limit is documented as red.**

- **T0:** met (211 tests, lint, example compilation).
- **T1 (Sonnet, 19 evals):** acceptance criteria met on the latest run of each eval as of 2026-10-19 (AC-1 8/8, AC-2 5/5, AC-3 54/54, AC-4 5/5, AC-5 56/56, AC-6 19/19, AC-7 55/55, AC-8 18/18, AC-9 36/36, AC-10 19/19,
  AC-11 21/21 — only eval 17 exercises consent —, compiles 19/19). **Caveat:** eval 17 was run five more times on 2026-10-20; one of those runs skipped the monitoring question (AC-5) and the latest run passes it, so AC-5 reads 56/56 on the
  latest run of every eval, with eval 17 resting on a single post-fix run. **Question limit: not met** — the latest transcripts predate the rule that matters (see below).
- **T2 (Opus, 7 core evals):** acceptance criteria met (`049a1c6`; AC-1 5/5, AC-2 2/2, AC-3 20/20, AC-4 1/1, AC-5 21/21, AC-6 7/7, AC-7 21/21, AC-8 7/7, AC-9 14/14, AC-10 7/7, AC-11 9/9, compiles 7/7). **Question
  limit: not met** under the new unit on 6 of 7 runs, which predate the first-turn rule.
- **T3 (Opus triggers):** met on the description as applied (100 % of positives, 0 of 28 negatives measured; the caveats are in the round log).
- **T4 (all 19 on Opus, BOM upgrades only):** not run.
- **Question limit, as its own line.** Unit (since 2026-10-20): an ask that needs a decision, four per turn (section 4.2). *Every one of the 26 latest saved transcripts (19 Sonnet, 7 Opus) predates the first-turn rule (`1b3ea81`), and
  all but four predate the unit in SKILL.md; under the unit, 3 of the 19 Sonnet and 1 of the 7 Opus transcripts are within it. A run that predates a rule is not evidence against it: those figures describe the skill before the rule.* Runs made
  after the unit was written in: evals 9 and 14 (Sonnet) within; 15 (Opus) within after the first-turn rule, over before it (5 asks); 17 (Sonnet) over by 8, then by 1, then within in the run that skipped the monitoring question, then over by one ask in two turns on its last run (compound items counted as one). **Three of the four evals that ever tripped
  the limit (9, 14, 15) pass it, one run each; the fourth (17) does not pass it with the monitoring question asked.** A full re-run under the unit would cost about 32 – 34 USD (measured: Sonnet 19 evals about 13 – 15, Opus core
  about 19) and has not been bought: **the limit's state across the suite is unknown, not green.**
- **Known open defects:** the question limit on eval 17 (compound items counted as one ask by the model, five runs in a row, each rule version moving the failure to the next shape); the dropped monitoring question is fixed in one run only; all the open instrument items (below).

**What a green gate does not cover:** T4 on a BOM upgrade; one run per eval (criteria shown satisfiable on the model users run, not reliable); AC-11 resting on eval 17 alone; the checker state (many reds turned green by corrections during
the campaign, each its own commit with a test; the unit of the limit itself changed on 2026-10-20); a request without a question mark or confirmation verb is invisible to the ask count; trigger accuracy outside a QALIPSIS project
was never measured. **Instrument errors outnumber skill defects about three to one in what this exercise found** (27 instrument faults, 7 skill defects, 2 reference bugs — see the first section of `evals/README.md`); the worked example is the question
limit: four rounds of greens produced by a ruler that counted numbered items, while the acceptance criteria were unaffected. When a check fails, read the transcript before changing the skill.

**The next money, in priority order (costs from this campaign's measurements):**
1. **Compound items on eval 17 (about 3 – 5 USD, Sonnet):** the model counts items, not asks; the two shapes left are an item with two decisions ("which operations, and is this a test environment?") and "Should I keep it, and do you want the live console on?".
   Decide first whether a rule can ask the model to count differently, or whether the unit should be calibrated (a compound that is one decision in the user's mind, such as a default and its confirmation, may not deserve two asks); measure eval 17 twice (each run 1.5 – 2.5).
2. **Re-run T1 under the final instruments (about 13 – 15 USD, Sonnet, 19 evals):** turns "unknown" into a number for the limit on the cheap model, and refreshes every acceptance criterion on the current SKILL.md.
3. **Re-run T2 under the unit (about 19 USD, Opus, 7 core evals; eval 17 alone cost 8.02, the others 1.4 – 2.6):** after items 1 and 2.
4. **AC-12 positives with no project in the working directory (about 3 USD, Opus, 10 positives x 3).**
   Beyond these: the 12 evals that have never run on Opus on the current skill (T4), roughly 24 – 30 USD.
   A full T1 + T2 re-run is about 32 – 34 USD and has not been bought.

### 4.2 Specification amendment recorded here (the specification itself is an untracked working copy)

**2026-10-20, §5: "at most 4 questions per turn" becomes "at most four asks per turn".** Decided by Eric Jesse, drafted by the evaluation session. An ask is something that needs a decision from the user: a question,
a sub-bullet, parenthetical or trailing paragraph that asks, each half of a compound question; a confirmation of a table or list already shown is one ask. The gate's items and the TCP questions span turns, in phase
order, generation blocked until all are confirmed. **Reason:** "questions" had no unit, and the limit was exceeded by five different routes after successive tightenings. **Evidence:** the six breaching turns are
fixtures with their counts in `tests/test_asks.py`; the delta on the saved runs is in the round log (round 7). FR-11 (events and meters targets) is unchanged in wording and now has a check.

## 5. Update propagation to users

| Audience | How users get updates |
|---|---|
| Public users | Refresh the public marketplace, then update the plugin. Release notes tell users when an update is needed |
| Internal team | Same mechanism on the private marketplace (`next`) |
| Users on an older QALIPSIS | Install the matching maintenance version, chosen from the compatibility matrix by its `+bom` suffix |

Every release note states:
- the QALIPSIS BOM it targets
- any change to the conversation flow that users will notice (new or removed questions)
- any change to the generated code conventions, and whether existing scenarios need edits
- export targets and report publishers added or removed

## 6. Rollback

- Every published version stays installable, so a rollback means repointing the stable marketplace entry to the previous tag.
- A regression found after publication becomes a PATCH release. Republishing over a tag is never allowed.

## 7. Feedback loop

- **Issue templates:** "scenario did not compile", "wrong DSL usage", "missing plugin / exporter". Each asks for the scenario and the error.
- **Eval growth:** every confirmed bug becomes an eval case before the fix is merged.
- **Internal dogfooding** on `next` before each stable release.
- **v2:** the MCP server's live step catalog removes most of the reference regeneration. The upgrade pipeline then shrinks to the BOM bump and the evals.
- **Quarterly review:** prune reference content that is never loaded, re-tune the skill description, and check SKILL.md stays under 300 lines.

## 8. Ownership

| Area | Owner |
|---|---|
| Upgrade decision and sync job dispatch | QALIPSIS lead architect |
| CI, packaging, marketplaces | QALIPSIS platform team |
| SKILL.md, references review | Scenario DSL maintainer |
| Evals | Shared; each bug fix adds a case |

## 9. Decisions log

| # | Topic | Decision |
|---|---|---|
| 1 | Version format | BOM version in the build metadata: `+bom<version>` |
| 2 | `next` channel | Internal only, private marketplace |
| 3 | Support window | Next QALIPSIS minor + 6 months |
| 4 | Editions | No commercial edition; OSS only |

## 10. Naming and license (plugin name decided; the rest are suggestions)

### Repositories and plugin name
| Item | Suggestion | Rationale |
|---|---|---|
| Public marketplace repo | `qalipsis/claude-plugins` | It lives under the existing `qalipsis` GitHub org next to `qalipsis-examples`, and can host future plugins (for example the v2 MCP server or a Playwright helper) |
| Private marketplace repo | `aeris/qalipsis-claude-plugins-next` | Clearly internal; mirrors the public one |
| Plugin name | **`qalipsis-scenarios` (decided)** | Short, names the domain and the output; reads well in `/plugin install qalipsis-scenarios@…` |
| Skill name | `qalipsis-scenario` | Singular: one invocation produces one scenario |
| Command | `/new-scenario` (+ `/fix-scenario` in v2) | Verb-first and consistent |

Alternatives: `qalipsis-scenario-builder` (more explicit, longer), or `qalipsis-copilot` (catchy, but "copilot" is a third-party brand, so better avoided).

### License
- **Recommended: Apache-2.0.** It is permissive with an explicit patent grant, and it is the common choice for developer tooling and Claude plugins. It lets customers fork and adapt the skill internally without friction.
- **Alternative:** align with the license of the QALIPSIS core repositories, if consistency across the `qalipsis` org matters more than permissiveness.
- In both cases, the reference files derived from the QALIPSIS documentation inherit the documentation's license terms. Add a `NOTICE` file that states this.
