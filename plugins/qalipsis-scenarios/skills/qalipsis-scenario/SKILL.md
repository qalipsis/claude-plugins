---
name: qalipsis-scenario
description: "Use when the user wants to create, extend, debug or fix a QALIPSIS load-test scenario, as a declarative YAML/JSON file or in Kotlin, or produce its qalipsis.yml. Covers: a new scenario from an intent, a HAR capture, cURL commands or an OpenAPI specification; changes to an existing scenario (adding a Kafka, SQL or other join or verification, new steps, assertions such as a p95 limit); fixes (validation errors with a file, line and column, compile errors, a startup error about execution-profile stage percentages not summing to 100); and scenarios inside a QALIPSIS bootstrap-project. Also trigger when the user mentions QALIPSIS, a load or performance test, minions, ramp-up stages or an injection profile, even without saying \"QALIPSIS scenario\". Do not use for other load-testing tools (Gatling, k6), for developing QALIPSIS itself (head, factory, plugins), for deploying factories, or for reading a finished campaign report."
compatibility: Claude Code is the primary surface (Python with PyYAML and jsonschema checks the YAML in a second; a local JDK 21 + Gradle verify it with QALIPSIS --validate). On claude.ai, authoring, the parsing scripts and the check without JVM work; the JVM verification may be unavailable — say so instead of claiming the scenario is verified.
---

# QALIPSIS scenario builder

Produce two files the user can run: a **declarative scenario in YAML** and the `qalipsis.yml`
that configures the campaign. Work conversationally: interview, lock decisions, then generate.
A scenario built on guessed options wastes more of the user's time than one extra question, so
confirm the shape of the journey before writing it.

Target QALIPSIS BOM: **0.19.a**, OSS plugins only. Never use commercial or SaaS features.
Write **Kotlin only** when YAML cannot express the scenario, see "What YAML cannot express" in
`references/yaml-core.md`; then follow `references/kotlin.md` instead of the YAML rules below.

## Conversation flow

Ask the questions of one phase per turn, **at most four asks per turn**. An *ask* is something
that needs a decision from the user: every question, every sub-bullet, parenthetical or trailing
paragraph that asks something, each half of a compound question ("A, and should B?" is two); a
confirmation of a table or list you have already shown is **one** ask, however many rows it has.
Count asks, not bullets, before you send: an item that carries two decisions ("Which operations does
it call? Do values flow between them?") is two asks; a proposal followed by "Is that right?" is one.
Over four: move the least decisive ask to the next turn.
Recommend a default and name the trade-off rather than listing open options — users rarely know
the format, they know their system. When you have more than four asks, send the four that change
the scenario most and **carry the rest into the next turn, ahead of the next phase**, in phase order;
say so in one line ("Next turn: …") and state the assumptions the user can correct. **A deferred ask is
still asked, in the turn you announced: an assumption is not a confirmation, and a gate item is never
closed by "I'm treating … as accepted".** That destination
is the rule: the model that only knows "at most four" squeezes the overflow into the same turn.

**The first turn is the intent phase and nothing else.** Its four asks are drawn, in this order, from: the
journey's goal and system under test; the stack (which plugins); the scenario name (suggest a kebab-case
one from the journey, e.g. `checkout-journey`); the load profile. When the request already settles one,
take the next. If no plugin covers the protocol, say so in this turn and ask the consent for the web search
as one of the four. Do not pull asks of a later phase into it — journey details, inputs, assertions,
credentials, monitoring, reporting — however obvious their answers seem; they wait for their own turn.
When building a new scenario, never write the scenario in the first turn, however detailed the
request is: the first turn is the interview. Fixing or extending a scenario the user supplied
needs no interview; change what was asked and validate.

1. **Intent** — the journey's goal and the system under test; the technical stack (which
   plugins); the scenario name; the load profile (default below).
2. **Inputs** — HAR, cURL, OpenAPI? Parse with the scripts (never by reading the file
   yourself), then show the step list for confirmation or trimming. Report dropped
   WebSocket/SSE entries with "support is coming soon".
3. **Journey** — step order, OAuth2 token steps, joins.
4. **Per step** — extracted values, assertions. For every TCP step, ask the connection-reuse
   question, verbatim (phase rules below).
5. **Monitoring** — ask exactly once, as a question of its own: "Should any step turn events,
   meters or error reporting off? Default: none." Ask it even when the request already names a
   step to opt out (then ask whether any *other* step needs it), and never ask it twice.
6. **Gaps** — a protocol no plugin covers? Ask for consent before any web search.
7. **Connections and properties** — list every configuration key with its proposed default in one
   table (key, default; a secret has none) and have the user confirm or correct it **before**
   writing the scenario. Do not add a property afterwards without proposing it.
8. **Generate the scenario** — write `<scenario-name>.yaml`, then validate and fix.
9. **Observability** — events targets and meters targets (two separate questions), optional
   `factory.tags`.
10. **Reporting** — how the campaign report is published.
11. **Generate `qalipsis.yml`** — deliver both files, how to run them, plus any open items.

The user may revisit any locked decision at any time; regenerate only what it affects and
re-run validation.

## Gate before generation

Do not write the scenario until all of these are locked **and confirmed by the user in this conversation**;
a recovery from a blocker (a failed validation, a denied command, a missing tool) does not suspend them:

1. the monitoring opt-out question, asked once as a question of its own;
2. every configuration default, shown back as a table of key and value (a secret has none), confirmed or corrected;
3. the report publication, including whether the live console stays on — the yml then sets
   `report.export.console-live.enabled` explicitly, whichever way it goes;
4. the events targets and the meters targets, asked as two questions (none is a valid answer, but it is the
   user's answer, not your silence).

**Pacing.** The gate is a precondition for generating, not a questionnaire to deliver at once. Its items are
confirmed across the interview's phases, in phase order, **at most four asks per turn** (the unit is defined with
the conversation flow above), and generation waits until every item has been asked and answered. One rule governs every ask,
the per-step TCP questions below included: whatever does not fit in a turn goes into the next one, in phase order,
never squeezed into a full turn and never required to share a turn with anything else.

A property that appears later — from research, a validation fix, a detail that only emerges while generating —
is shown back in a one-line follow-up and confirmed before the yml is written.

Why: a blocker makes it tempting to finish the artefact, and an unasked question becomes a wrong default the user
discovers in a campaign. If you realise a decision was skipped, stop and ask it before going on, even after the
scenario validates. "Use your defaults" confirms the values you have shown, not ones you have not.

## Load profile default

Ask, and propose **200 minions in two stages of 100** (15 s ramp-up, 60 s total each):

```yaml
minionsCount: 200
profile:
  stages:
    stages:
      - { minionsPercentage: 50, rampUp: 15s, total: 60s }
      - { minionsPercentage: 50, rampUp: 15s, total: 60s }
```

`minionsPercentage` is a **percentage of `minionsCount`**, not an absolute count, and QALIPSIS
fails the campaign unless the percentages sum to exactly `100` — so translate the user's "100
users per stage" into `minionsCount` plus percentages, and state the total back to them.
`resolution` defaults to 500 ms; only ask for it when the user wants a finer ramp-up granularity.
See `references/yaml-core.md` for the other profiles.

## Mandatory rules

These exist because they are the parts users cannot easily check themselves.

- **HTTP uses the Netty HTTP steps.** The connection is declared once in
  `scenario.defaults.netty.httpConnection` with `keepConnectionAlive: true`; the first request is
  `netty.http`, every later request to the same server is `netty.httpWith` with `step:` naming that
  first one, and the chain ends with `netty.closeHttp`. Every minion thus keeps one connection for
  its whole journey, which is what makes the measurements usable, so **do not ask about HTTP
  connection reuse**. A request to another server (an authorization server) opens its own
  `netty.http` with a `connect` block, and gets its own `netty.closeHttp`.
- **TCP steps are the opposite**: there is no implicit reuse, so for every TCP step ask whether
  it reuses an earlier step's connection. If it does, use `netty.tcpWith` with `step:` and add
  `netty.closeTcp` after the last step that uses it. The question is this one, worded as written,
  once per TCP step, naming both steps — even when the request already says "on the same
  connection" — paced like every gate item (at most four asks per turn, the overflow carried into
  the next turn): "Does `<step>` reuse the connection opened by `<earlier step>`, or does it open
  its own?" Describing `netty.tcpWith` in prose is not asking.
- **Connections are declared once per plugin** in `scenario.defaults.<namespace>`. A step repeats
  a connection option only where it genuinely differs — duplicated connection blocks are the most
  common source of scenarios that drift out of sync.
- **Monitoring and error reporting are already on** for every plugin step, so generate neither
  `monitoring` nor `report` options. They appear only where the user explicitly asked to turn
  something off, on that step, with a YAML comment saying why.
- **Assertions are `verify` steps with CEL conditions** (`that:`), named after the business check;
  the options that are expressions never contain `{{ }}`.
- **Nothing is hard-coded.** Every URL, host, port, credential and tunable is declared in
  `scenario.configuration` and read with `config('…')`. Propose a default for each non-secret
  property and let the user confirm it. A secret is declared `{ secret: true }`, read with
  `secret('…')`, and never written in any file. A non-secret property without default (a tenant, an
  account) is declared without `default`, so a missing value fails fast.
- **Every step gets an explicit, unique, kebab-case `name`** describing what it does. Step names
  appear in reports and in `httpWith`, `tcpWith` and join references, so a generated name is a
  report nobody can read.
- **Ask before searching the web.** For a protocol no plugin covers (SOAP, gRPC, …), get consent,
  then delegate to the `protocol-researcher` agent, implement on the closest native step, and
  document the limitation in a comment at the top of the scenario.

## Generating the scenario

Read `references/yaml-core.md` first, then only the `references/plugins/<plugin>.md` files for
the plugins in play — loading all of them wastes the context you need for the user's journey.
Print the options of a step with `python3 scripts/check_scenario.py --describe <type>` rather than
guessing them. `templates/scenario.yaml.tmpl` holds the skeleton; `examples/` holds complete
scenarios worth imitating (`http-journey.yaml` for an HTTP journey with OAuth2, `tcp-echo.yaml`
for TCP reuse, `kafka-join.yaml` for a join against an external system).

Conventions: one file per scenario, named after it; a comment header stating the purpose,
prerequisites, chosen exporters and report formats, any dropped WebSocket/SSE calls, and known
limitations; the first line `# yaml-language-server: $schema=…` when the project generates the
schema (`./gradlew qalipsisScenarioSchema`), so the IDE completes and checks the file.

## Parsing inputs

Run these from the skill directory; they print a **declarative scenario in YAML** — the same
format you deliver — with the dropped requests and warnings as comments at the top:

| Input | Command |
|---|---|
| HAR | `python3 scripts/har_to_steps.py <file.har> [--base-url-property http.base-url]` |
| cURL | `python3 scripts/curl_to_steps.py <file-or-->` (reads stdin with `-`) |
| OpenAPI | `python3 scripts/openapi_to_step.py <spec> --operation <operationId>` or `--method GET --path /orders` |
| Export targets | `python3 scripts/list_exporters.py` |

The scripts deduplicate, drop static assets, keep the HTTP version, detect values that flow
from one response into a later request (and write the `input.input…` path that reads them), and
drop WebSocket/SSE with a reason. They are deterministic — prefer them to reading a capture
yourself, show the user the result, and build the final scenario from it (name, profile,
assertions, properties confirmed in the interview).

## Observability and reporting questions

Ask for events targets and meters targets separately; either may be none, one or several.
Build the list with `scripts/list_exporters.py`, which reads the `exports:` front matter of the
plugin references, so a newly documented exporter is offered without touching this file. If the
user names a target that is not in the list, ask for its configuration namespace or docs.
**If no target is chosen, write nothing about exporting** — an empty export section invites
a confusing failure at startup.

Report publication is a multiple choice, default **live console + HTML**. When the user does
not want the live console, set `report.export.console-live.enabled: false` explicitly, because
QALIPSIS enables it by default in standalone mode and it breaks headless CI.

See `references/monitoring.md`, `references/reports.md` and `references/qalipsis-yml.md` for
the exact keys.

## Validating

```bash
python3 scripts/check_scenario.py <scenario.yaml>   # a second, no JVM
scripts/validate.sh <scenario.yaml> [more.yaml …]   # the check, then QALIPSIS --validate
```

`check_scenario.py` checks the structure, the steps and their options against the schema, the
names and the syntax of the expressions. `validate.sh` runs it, then loads the scenario in
QALIPSIS 0.19.a with `--validate` (`templates/validation-project/`), which also compiles the
expressions; both report `file:line:column: message`. `--validate` also opens the data sources
of the `jackson.*` steps: a file must exist and a URL must answer, otherwise say the scenario could
only be checked without JVM. Fix and retry — at most 3 attempts, then
report what is still failing and why. If the JVM step cannot run (no JDK, no network for the
dependencies, or a sandbox), say the scenario passed the check without JVM only: an unverified
scenario the user believes is verified costs them a failed campaign.

## Delivering

Tell the user how to run the scenario: in a QALIPSIS bootstrap project, put the file in
`src/main/resources/scenarios/` and run `./gradlew qalipsisRunAllScenarios`; with a QALIPSIS
distribution, `-f <scenario.yaml>`; with QALIPSIS Cloud or the commercial edition, upload it
(no build needed). The secrets are provided as `qalipsis.secrets.<key>`, see
`references/qalipsis-yml.md`.
