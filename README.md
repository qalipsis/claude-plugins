# QALIPSIS Claude plugins

Claude plugins for [QALIPSIS](https://qalipsis.io), the distributed load and performance testing
platform. This repository is also the public marketplace that serves them.

| Plugin | What it does |
|---|---|
| [`qalipsis-scenarios`](plugins/qalipsis-scenarios) | Builds and maintains QALIPSIS load-test scenarios in Kotlin — from your intent, a HAR capture, cURL commands or an OpenAPI specification — and generates the matching `qalipsis.yml`. |

## Why

Writing a QALIPSIS scenario means writing Kotlin against a deliberately generic DSL. Getting the
shape right is easy; getting the details right — which HTTP plugin, where connection settings
belong, which assertions library, how an execution profile is expressed — is where the time goes,
and a scenario that compiles but measures the wrong thing costs more than one that fails to
compile.

The goal of this plugin is that a QALIPSIS user can describe the journey they care about, or hand
over a capture of it, and get back a scenario that compiles against their QALIPSIS version,
carries no hard-coded endpoint or credential, and asserts what they actually asked about — and
can keep it up to date as the system under test changes, with low effort.

## Install

```bash
/plugin marketplace add qalipsis/claude-plugins
/plugin install qalipsis-scenarios@qalipsis
```

Then start a scenario:

```
/new-scenario capture.har
```

or just say what you need — "load test POST /api/orders with 500 users ramping over 3 minutes" —
and the skill takes over.

## What the plugin gives you

- **An interview, then code.** It settles the journey, the load profile, the package and the
  properties before writing Kotlin, because a scenario built on guesses costs more time than one
  extra question.
- **Deterministic parsing.** HAR captures, cURL commands and OpenAPI specifications are parsed by
  bundled Python scripts, not read by eye: assets and duplicates are dropped, the HTTP version is
  kept, values that flow from one response into a later request are detected, and WebSocket/SSE
  calls are reported as out of scope.
- **The real 0.18.x DSL.** One reference file per OSS plugin, written from the QALIPSIS sources
  and documentation: namespaces, `defaults { }` blocks, steps, configuration namespaces, and the
  places where the published documentation is out of date.
- **Scenarios that compile.** The generated file is compiled against the pinned QALIPSIS BOM
  before you see it, and when compilation cannot run the plugin says so instead of implying the
  scenario is verified.
- **No secrets in your repository.** Every endpoint and credential becomes a `@Property`; secrets
  have no default and resolve from environment variables.

## How it works

| Piece | What it owns |
|---|---|
| `SKILL.md` (161 lines) | The 11-phase interview and the mandatory rules. Kept under 300 lines — CI enforces it — because instruction-following degrades as it grows. |
| `references/dsl-core.md` | Scenario skeleton, `@Property`, execution profiles, plugin defaults, step catalogue, Kotest `verify {}`, meter assertions, joins, retries, imports. |
| `references/monitoring.md`, `reports.md`, `auth.md`, `qalipsis-yml.md` | One cross-cutting concern each, with the exact configuration keys. |
| `references/plugins/<plugin>.md` (18 files) | Per plugin: namespace, `defaults {}`, steps, options, export namespaces, import paths, gotchas. Front matter declares `exports:` / `publishes:`, which is how export targets are discovered. |
| `references/step-graph.schema.json` | The contract between the parsers and the generator. |
| `scripts/` | HAR, cURL and OpenAPI/Swagger parsers, exporter discovery, `validate.sh`. |
| `templates/` | Scenario and `qalipsis.yml` skeletons, plus the Gradle validation project. |
| `examples/` | Three scenarios that compile: HTTP + OAuth2, TCP with connection reuse, HTTP + Kafka join. |
| `evals/` | The acceptance criteria as runnable checks, the prompt suite, and the spend guard. |

**One shape for three inputs.** Every parser emits the same step graph — scenario header,
ordered steps with requests, extractions and verifications, what was dropped and why, joins,
properties with their secret flags, export targets, report publishers. So the generator has one
job, the user confirms one summary, and a new input format needs only a new parser.

**References written from the sources, not only the docs.** Where the two disagree the sources
win, and the reference says so. The consequential one: the published documentation states that
monitoring is disabled per step, while every plugin step specification in 0.18.x initialises with
`StepMonitoringConfiguration().all()`. A reference copied from the docs would teach the model to
emit `monitoring { all() }` everywhere — noise that hides the lines a reviewer needs.

**Two deliberate deviations from the specification**, because the 0.18.x sources contradict it:
`stages { stage(...) }` takes a **percentage** of `minionsCount`, not an absolute count, and the
percentages must sum to exactly `100.0` at runtime — so the default profile is 200 minions in two
stages of 50 %; and `defaults { }` does accept `monitoring { }` (though generated scenarios emit
neither `monitoring {}` nor `report {}`, since both are on by default).

**Pinned versions are properties, not literals.** `qalipsis.version`,
`qalipsis.gradle.plugin.version`, `kotest.version` and `jackson.version` live in the validation
project's `gradle.properties`; the Gradle plugin version is resolved in `settings.gradle.kts`
because a `plugins {}` block cannot read a property. `tools/bump_bom.py` moves them together,
`tools/lint_plugin.py` fails the build when they drift, and any of them can be overridden for a
single run: `QALIPSIS_VERSION=0.18.g scripts/validate.sh MyScenario.kt`.

## What is measured, and what is not

The acceptance criteria are runnable: `evals/check_output.py` reads the generated files,
`evals/check_transcript.py` reads the conversation, and `evals/run_evals.sh` adds the model and a
per-call spend guard. State as of 2026-10-19, on QALIPSIS 0.18.f:

| | Status |
|---|---|
| Unit tests, plugin lint, example compilation | 180 tests pass; lint clean; all three examples compile against 0.18.f |
| AC-12 trigger accuracy | **Passes on `claude-opus-5`**: 30/30 positives, 0/28 negatives (a floor — 7 calls hit the per-call cap) |
| AC-4 TCP reuse question | Fixed and measured: 3/3 on Sonnet, 1/1 on a partial Opus run; previously 0/1 on Opus |
| Generation evals | 9 of 19 scored on Sonnet, 4 of 19 on Opus, one run each |
| **Release gate** | **Not met** — see [docs/release-strategy.md](docs/release-strategy.md) §4.1 |

Known open points, all recorded with the method for settling them: the per-step TCP question
competes with the four-question-per-turn rule (one sample resolved it by spreading questions over
turns, which the rule as written does not allow); AC-11 has one sample; the trigger result has
never been measured outside a QALIPSIS project.

## Requirements

| For | You need |
|---|---|
| Authoring, parsing | Claude Code (primary surface) or claude.ai; Python 3.9+ for the scripts; PyYAML only for YAML OpenAPI specs |
| Compilation validation | A JDK 11+ and network access to the QALIPSIS artifacts |
| Running campaigns | A QALIPSIS project — see [bootstrap-project](https://github.com/qalipsis/qalipsis-bootstrap) and the [Gradle plugin](https://github.com/qalipsis/qalipsis-gradle-plugin) |

## Supported technologies

Every open-source QALIPSIS plugin: Apache HTTP (all HTTP steps), Netty (TCP, UDP, MQTT), Kafka,
JMS, Jakarta EE messaging, RabbitMQ, Redis (Lettuce), SQL, R2DBC jasync, MongoDB, Cassandra,
Elasticsearch, InfluxDB, Graphite, TimescaleDB, Jackson (CSV/JSON/XML data sources), Mail and
Slack (report publication).

Not supported: WebSocket and SSE (no QALIPSIS step in 0.18.f — such requests are dropped with a
warning), commercial and SaaS features, and running campaigns in QALIPSIS Cloud from the chat.

## Compatibility

See [COMPATIBILITY.md](COMPATIBILITY.md). This release targets **QALIPSIS 0.18.f** and OSS
plugins only.

## Repository layout

```
plugins/qalipsis-scenarios/     the plugin
  commands/new-scenario.md      slash command
  agents/protocol-researcher.md researches protocols with no plugin, after your consent
  skills/qalipsis-scenario/
    SKILL.md                    the workflow and its rules
    references/                 core DSL, monitoring, reports, auth, qalipsis.yml, 18 plugins
    examples/                   complete scenarios worth imitating
    templates/                  scenario and qalipsis.yml skeletons + the validation project
    scripts/                    HAR / cURL / OpenAPI parsers, exporter discovery, validate.sh
docs/maintenance.md             what to change and what to measure per kind of QALIPSIS change
docs/release-strategy.md        channels, versioning, upgrade pipeline, tiered release gate
evals/reports/                  what each measurement round found, and what it cost
evals/                          acceptance-criteria checks and the eval suite
tests/                          unit tests for the parsers and the checkers
tools/                          plugin lint, BOM bump, DSL surface extraction
```

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install pytest jsonschema pyyaml
.venv/bin/python -m pytest tests -q        # parsers, checkers, version helper
python3 tools/lint_plugin.py               # manifests, front matter, SKILL.md size, pinned versions
python3 tools/versions.py                  # the pinned QALIPSIS, Gradle plugin, Kotest, Jackson versions
python3 evals/check_output.py plugins/qalipsis-scenarios/skills/qalipsis-scenario/examples/HttpJourneyScenario.kt
```

Versions live as properties in the validation project, so an upgrade is one edit — or one flag:

```bash
python3 tools/bump_bom.py 0.18.g --gradle-plugin 0.1.7
QALIPSIS_VERSION=0.18.g plugins/qalipsis-scenarios/skills/qalipsis-scenario/scripts/validate.sh MyScenario.kt
```

The eval suite ([evals/README.md](evals/README.md)) is run by hand before a release; CI runs the
unit tests, the lint and the compilation of the bundled examples.

[docs/maintenance.md](docs/maintenance.md) is the per-case workflow: the BOM moving, a new
QALIPSIS plugin, a plugin gaining features, or an existing plugin's DSL changing — what to edit in
each case, which evals exercise which plugin, and what the measurement costs. Most changes need
1 to 5 USD of evaluation; only a BOM upgrade needs the full suite.

Upgrading to a new QALIPSIS release follows [docs/release-strategy.md](docs/release-strategy.md):
dispatch the sync workflow, review the reference diff, run the evals, then publish.

## License

Apache-2.0 — see [LICENSE](LICENSE). The reference files are derived from the QALIPSIS
documentation and sources and inherit their terms; see [NOTICE](NOTICE).
