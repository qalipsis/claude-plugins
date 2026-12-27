# Kotlin scenarios — when YAML is not enough

Write a Kotlin scenario only in the cases listed under "What YAML cannot express" in
`references/yaml-core.md`, or when the user asks for Kotlin or brings a Kotlin scenario to extend
or fix. Say why in one line when you choose Kotlin for a new scenario: it needs a Gradle project
and a compilation, which YAML does not.

The conversation flow, the gate and every rule of `SKILL.md` stay the same; only the artefact
changes. Read `references/dsl-core.md`, then the Kotlin sections of the plugin references, and
`templates/Scenario.kt.tmpl`. Examples: `examples/TcpEchoScenario.kt`, `examples/KafkaJoinScenario.kt`.

## What differs from YAML

- **Package.** Ask for the Kotlin package in the intent phase, in place of the scenario name
  (suggest one from the user's company and scenario name, e.g. `io.aeris.qalipsis.checkout`).
- **Properties.** Every URL, host, port, credential and tunable is a `@ScenarioParameter` parameter
  of the `@Scenario` function. A credential is a secret: a parameter of type `Secret`, without
  default, read with `.value` inside the steps, and written in `qalipsis.yml` as
  `qalipsis.secrets.<key>: ${ENV_VAR}`; any other property without default is written as `${ENV_VAR}`.
- **HTTP** uses the Netty plugin (`netty().http { }`, `httpWith("<step>")`, `closeHttp("<step>")`),
  the HTTP plugin of QALIPSIS 0.18 no longer exists. The connection is declared once in
  `netty().defaults { httpConnection { url(baseUrl) } }` with `keepConnectionAlive = true`.
- **TCP** reuse: `tcpWith("<step>")` and `closeTcp("<step>")`, after asking the reuse question.
- **Connections** are declared once per plugin in `<namespace>().defaults { … }`.
- **Assertions** use Kotest (`shouldBe`, `assertSoftly`, …) inside `verify {}`, never assertk or
  JUnit assertions.
- **Monitoring and reporting** are on by default: no `monitoring {}` nor `report {}` unless the
  user asked to turn something off, on that step, with a comment saying why.
- **Names.** Every step gets `name = "<kebab-case>"` in its specification or in `.configure { }`.
- **Header.** One class per scenario in the confirmed package; a KDoc stating purpose,
  prerequisites, chosen exporters and report formats, dropped WebSocket/SSE calls, and limitations.
- **Parsed inputs.** The parsers print YAML; translate its steps into the DSL, keeping the names,
  the requests, the properties and the assertions.

## Validating

`scripts/validate.sh <MyScenario.kt>` compiles the scenario against QALIPSIS 0.19.a with every
OSS plugin and Kotest. Read the compiler output, fix the code, retry — at most 3 attempts. If
compilation cannot run, say so rather than implying the scenario compiles.

## Delivering

The scenario goes into a Gradle project with the QALIPSIS bootstrap plugin
(`src/main/kotlin/…`), and runs with `./gradlew qalipsisRunAllScenarios`.
