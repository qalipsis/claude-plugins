# qalipsis-scenarios

Create, extend and fix QALIPSIS load-test scenarios in Kotlin, and generate the matching
`qalipsis.yml`.

## Usage

```
/new-scenario                       # start from a conversation
/new-scenario capture.har           # start from a browser capture
/new-scenario openapi.yaml          # start from an API specification
/new-scenario journey.curl          # start from cURL commands
```

The skill also triggers on its own when you ask for a QALIPSIS scenario, a load test, an
injection profile, or to turn a capture or a specification into a performance test.

## What it produces

1. `<ScenarioName>.kt` — one `@Scenario` function, plugin connections declared once in
   `scenario { }`, `@ScenarioParameter` for every endpoint and credential, Kotest assertions in
   `verify { }`, every step named, a KDoc header stating prerequisites and limitations.
2. `qalipsis.yml` — the properties with the defaults you confirmed, the exporters you chose (and
   nothing about exporting if you chose none), and the report publishers.

Both are compiled against QALIPSIS 0.18.f before you see them.

## The questions it asks, and the ones it does not

It asks about: the journey and the system under test, the Kotlin package, the load profile
(default: 200 minions in two stages of 100, 15 s ramp-up, 60 s each), the steps and their
assertions, whether any step should stop recording events/meters/errors (once), where events and
meters go, how the report is published (default: live console + HTML), and the default value of
every property.

It does not ask about HTTP connection reuse: generated scenarios use the Apache HTTP plugin with
`WARMUP` and `shared = false`, so every minion starts with a warmed-up client. Say so if you want
`ON_DEMAND` or `POOL` instead. It always asks about TCP connection reuse, because Netty TCP keeps
no implicit connection and the answer changes what the test measures.

## Scripts you can run yourself

```bash
cd skills/qalipsis-scenario
python3 scripts/har_to_steps.py capture.har --host api.example.com
python3 scripts/curl_to_steps.py journey.curl
python3 scripts/openapi_to_step.py openapi.yaml --list
python3 scripts/openapi_to_step.py openapi.yaml --operation createOrder
python3 scripts/list_exporters.py
scripts/validate.sh MyScenario.kt
```

They all emit the step graph described in `skills/qalipsis-scenario/references/step-graph.schema.json`.

## Limitations

- WebSocket and SSE requests are dropped with a warning: QALIPSIS 0.18.f has no step for them.
- OSS plugins only — no commercial or SaaS features.
- Running campaigns in QALIPSIS Cloud from the chat is not part of this version.
- YAML OpenAPI specifications need PyYAML; JSON specifications need nothing.
