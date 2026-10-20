# Maintaining the plugin when QALIPSIS changes

Four kinds of change reach this plugin from QALIPSIS: the BOM moves, a plugin is added, a plugin
gains features, or an existing plugin's DSL changes. Each needs different work and a different
amount of evaluation, and the difference matters: a full evaluation of the suite costs about
45 USD, while most changes need 1 to 3.

This document says, per case, **how to make the change** and **what to measure**. The tiers it
refers to (T0 to T4) are defined in [release-strategy.md](release-strategy.md) §4.1.

## Before anything: the rule this plugin learned the hard way

**When a check fails, read the transcript before changing the skill.** Over the measurement
campaign of October 2026, about 27 faults were in the instruments (checkers, harness, eval
prompts) against 7 in the skill and 2 in the references. The clearest case: for four rounds the
skill looked compliant with the four-question limit because the checker counted numbered list
items rather than asks. A green that came from a checker fix is not an improvement in the skill,
so each such fix goes in its own commit with the test that proves the false positive.

Second rule, from the same campaign: **a rule that defers work must say what happens to the
deferred item.** Capping questions per turn created a queue, and the model emptied the queue by
deciding for the user — turning a required question into an assumption. Every iteration of a
pacing rule fixed the shape it named and moved the failure to the next shape.

## The map: what to touch

| Artifact | When it changes |
|---|---|
| `references/plugins/<plugin>.md` | anything about one plugin: namespace, steps, options, config namespaces, imports |
| its front matter (`plugin`, `namespace`, `coordinate`, `gradle`, `steps`, `exports`, `publishes`) | a step is added or removed, an export target or report publisher appears; `tools/lint_plugin.py` fails if a reference documents `events.export.*` without declaring `exports:` |
| `references/dsl-core.md` | the core DSL: profiles, `@Property`, step catalogue, joins, `verify {}` |
| `SKILL.md` | a mandatory rule or a phase of the interview |
| `references/step-graph.schema.json` | the parsers' output shape |
| `templates/validation-project/gradle.properties` | the pinned QALIPSIS, Gradle-plugin, Kotest and Jackson versions |
| `examples/*.kt` | a DSL change that touches HTTP, TCP, Kafka or SQL |
| `evals/check_output.py`, `check_transcript.py` | a rule's wording changed and the check must follow it — never one without the other |

Tools, all read-only unless stated:

```bash
python3 tools/versions.py                  # what is pinned
python3 tools/bump_bom.py 0.18.g           # moves every copy of the BOM (writes)
python3 tools/extract_dsl_facts.py --sources ~/src/qalipsis-plugins --out facts.json
python3 tools/lint_plugin.py               # 9 rules: manifests, front matter, skill size, versions
plugins/qalipsis-scenarios/skills/qalipsis-scenario/scripts/validate.sh <scenario.kt>
plugins/qalipsis-scenarios/skills/qalipsis-scenario/scripts/list_exporters.py
```

## Which eval exercises what

Pick the evals that touch the change instead of running the suite. Costs are measured means:
**Sonnet 0.6 – 1.7 USD per eval, Opus 1.4 – 3.2.**

| Plugin / area | Evals |
|---|---|
| Apache HTTP | 1, 2, 3, 4, 5, 6, 7, 8, 9, 14, 16, 17 |
| Netty TCP | 10 (single step), 19 (three steps) |
| Netty MQTT | 13 |
| Kafka | 11 |
| SQL | 12 |
| Redis (Lettuce) | 13 |
| Elasticsearch, Graphite (as export targets) | 15 |
| Report publishers (JUnit, console) | 16 |
| OpenAPI / Swagger input | 4, 5, 6 |
| HAR input | 1, 2, 3 |
| cURL input | 7, 8 |
| Execution profile / stages | 18 (repairs a scenario whose stages sum to 200 %) |
| Research path, consent (AC-11) | 17 — the only eval that exercises it |
| Cassandra, MongoDB, InfluxDB, JMS, Jakarta, RabbitMQ, r2dbc-jasync, Jackson, mail, slack, TimescaleDB | **no eval** — a change there is covered only by the lint, the reference itself and T0 |

## Case 1 — the QALIPSIS BOM changes

The compilation target of every generated scenario moves, so this is the only case that needs
T4.

**How.**

1. `python3 tools/bump_bom.py <version>` — it moves the BOM in the validation project, the
   manifest version metadata, the marketplace entry and the prose, and `tools/lint_plugin.py`
   fails if any copy drifts. Check the Gradle plugin, Kotest and Jackson versions at the same
   time (`--gradle-plugin`, `--kotest`, `--jackson`).
2. Run `tools/extract_dsl_facts.py` against the old and the new `qalipsis-plugins` checkout and
   **diff the two reports**. That diff names which namespaces, steps, `defaults` members and
   configuration namespaces moved, so only the affected references need reading.
3. Update those references. Where the published documentation and the sources disagree, the
   sources win and the reference says so.
4. **Check the two recorded deviations** (README, "How it works"): stages take a percentage and
   must sum to 100.0, and `defaults { }` accepts `monitoring { }`. If either changes in the new
   BOM, `SKILL.md` **and** `evals/check_output.py` change together — the
   `stage-percentages-sum-to-100` check encodes the first one.
5. `scripts/validate.sh examples/*.kt` — the three examples must compile against the new BOM
   before anything else is measured.

**What to measure.** T0, then T1 (all 19 on Sonnet, 13 – 17 USD), then T2 and T3. Then T4 (all
19 on Opus, 30 – 51) because the gate requires it for a BOM upgrade. Stop at the first failing
tier: a DSL break shows up as a compilation failure on Sonnet, and finding it there costs a
third of finding it on Opus. The signal to watch is `compiles`, which every eval asserts.

## Case 2 — a new QALIPSIS plugin exists

**How.**

1. Write `references/plugins/<plugin>.md`, under ~150 lines, with front matter: `plugin`,
   `namespace`, `coordinate`, `gradle` (the accessor in `qalipsis { plugins { … } }`), `steps`,
   and `exports: [events, meters]` or `publishes: [report]` where they apply. Follow an existing
   file — `kafka.md` for a step plugin, `timescaledb.md` for an exporter with no steps.
2. Take the facts from `tools/extract_dsl_facts.py`, not from the documentation alone: it prints
   the namespace, the steps, the `defaults` members, the configuration namespaces and whether
   monitoring is on by default per module.
3. Document the import paths. Kotlin cannot infer the `defaults` extension, and a missing
   `io.qalipsis.plugins.<plugin>.configuration.defaults` import is the most common compilation
   failure the campaign saw — once in the plugin's own bundled example.
4. The validation project uses `plugins { all() }`, so nothing there usually needs editing.
5. Run `scripts/list_exporters.py` and confirm the new target appears if it is an exporter.
   `tools/lint_plugin.py` fails a reference that documents `events.export.*` without declaring
   it, which is what keeps a documented exporter from being invisible to the skill.

**What to measure.** T0 (free) catches the front matter and declaration mistakes. Then **add an
eval only if the plugin introduces an interaction shape the suite has none of** — a new singleton
or poll semantic, a connection that must be reused, a new input format. Run that eval on Sonnet
once, about 1 USD. Do not re-run the suite: no other eval touches the new plugin. A plugin with
no eval is honest as long as the table above says so.

## Case 3 — an existing plugin gains features

A new step, a new option, a new export target.

**How.** Edit that one reference. Add the option with its default and the gotcha that makes it
worth documenting; add a new step function to the `steps:` front matter list; add
`exports:`/`publishes:` if the feature is an export target or a report publisher. Keep the file
under ~150 lines — if it no longer fits, the plugin probably deserves two references rather than
a longer one, because only the files for the plugins in play are loaded into the conversation.

**What to measure.** T0, then **one Sonnet run of each eval in the table above that touches that
plugin** (0.6 – 1.7 each). If no eval touches it and users are likely to ask for the feature, add
one — that is cheaper than discovering it from a user's report. Nothing else needs re-running: a
reference is only loaded when its plugin is in play.

## Case 4 — an existing plugin's DSL changes

The dangerous case: a rename, a changed signature, or changed semantics in something already
documented and possibly relied on by a mandatory rule.

**How.**

1. Diff `extract_dsl_facts.py` before and after. Then `grep -rn "<old symbol>"` across
   `references/`, `examples/`, `templates/` and `SKILL.md` — a renamed step usually appears in
   more than one place.
2. Update the reference, then the examples and templates that use it, then `scripts/validate.sh`
   on the three examples.
3. **If the change touches a mandatory rule, change the rule and its check in the same pull
   request, never one alone.** The pairs today:

   | Rule in `SKILL.md` | Check that measures it |
   |---|---|
   | Apache HTTP with `WARMUP`, `shared = false` | `apache-http-plugin`, `explicit-warmup-strategy` |
   | connection settings once in `defaults { }` | `connection-declared-once` |
   | no `monitoring {}` / `report {}` unless opting out | `no-redundant-monitoring`, `opt-outs-are-commented` |
   | Kotest in `verify {}` | `kotest-assertions-only` |
   | stage percentages sum to 100.0 | `stage-percentages-sum-to-100` |
   | every TCP step gets the reuse question | `tcp-reuse-question-asked`, `tcp-reuse-question-per-step` |
   | the gate before generation | `monitoring-question-asked-once`, `property-defaults-confirmed`, `observability-question-asked`, `console-live-explicit` |
   | one `defaults` import per plugin in use | `defaults-imports-present` |

4. A checker change needs its failing test first, built from a real transcript, then
   `python3 evals/rescore.py` over the saved transcripts and **a report of the delta in both
   directions**: which runs flip to green, which to red, and which earlier greens are now
   unverified.

**What to measure.** T0, then the evals that touch that plugin on Sonnet. If the change touches
one of the mandatory rules above, also run T1 in full and the T2 core evals that carry the
affected criterion on Opus — a rule change can move behaviour in evals that do not use the
plugin at all, which is exactly what the pacing-rule iterations demonstrated. Budget 2 to 5 USD
for a contained change, 25 to 30 for one that touches a rule.

## Cheat sheet

| Change | Tiers | Typical cost (USD) | Watch |
|---|---|---|---|
| BOM upgrade | T0, T1, T2, T3, T4 | 55 – 95 | `compiles`; the two recorded deviations |
| New plugin | T0 (+ 1 new eval) | 0 – 1 | front matter, `list_exporters.py`, import paths |
| Plugin gains features | T0 + the evals that touch it | 1 – 5 | the reference staying under ~150 lines |
| Plugin DSL changed, no rule touched | T0 + the evals that touch it | 2 – 5 | examples and templates, not just the reference |
| Plugin DSL changed, a rule touched | T0, T1, T2 | 25 – 30 | rule and check changed together; rescore delta |
| A checker changed | T0 + rescore (free) | 0 | the delta in both directions |

Record every round in `evals/reports/` the way the existing logs do: what was run, on which model
and which commit, what it cost, what failed, and what was left unmeasured. The value of those
logs is that a later reader can tell which numbers describe the skill as it is now and which
describe a version that no longer exists.
