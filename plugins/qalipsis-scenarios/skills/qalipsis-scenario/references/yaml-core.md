# Declarative scenarios — the format

Rules of the YAML (or JSON) scenarios of QALIPSIS 0.19. The options of every step are in
`references/scenario.schema.json`; print the ones of a step with
`python3 scripts/check_scenario.py --describe <type>` instead of reading the schema, and list the
types with `--list-steps`.

## Skeleton

```yaml
# yaml-language-server: $schema=scenario-schema.json
qalipsis: 1                       # version of the format, always 1
scenario:
  name: checkout                  # unique, kebab-case
  description: Orders products in the web shop
  minionsCount: 200
  profile:
    stages:
      stages:
        - { minionsPercentage: 50, rampUp: 15s, total: 60s }
        - { minionsPercentage: 50, rampUp: 15s, total: 60s }
  configuration:                  # every property and secret the scenario reads
    http.base-url: { default: "https://shop.example.com", description: Base URL of the shop }
    shop.api-token: { secret: true, description: Token of the API }
  defaults:                       # connection of each plugin, written once
    netty:
      httpConnection: { url: "{{ config('http.base-url') }}", version: HTTP_1_1, keepConnectionAlive: true }
load:                             # chain executed by every minion
  - netty.http: { name: list-products, request: /products, deserialize: json }
  - verify: { name: products-listed, that: input.response.statusCode == 200 }
  - netty.closeHttp: { name: close-list-products, step: list-products }
```

- An unknown key, or a key written twice, is an error.
- A chain is a list of steps; each item has exactly one step type as key, its options as value.
- `background` is a list of chains executed by a single minion, not under load.
- A YAML file can hold several scenarios separated by `---`.
- Durations carry a unit: `500ms`, `10s`, `5m`, `1h` (or ISO-8601 `PT10S`).
- Anchors (`&retry`) and aliases (`*retry`) reuse objects and lists in the same file.

## Load profiles

| Profile | YAML |
|---|---|
| Stages (default proposal) | `stages: { stages: [ { minionsPercentage: 50, rampUp: 15s, total: 60s }, … ] }`, optional `completion: HARD` |
| Regular | `regular: { periodMs: 1000, minionsCountProLaunch: 50 }` |
| Immediate | `profile: immediate` |
| Accelerating | `faster: { startPeriodMs: 2000, accelerator: 1.5, minPeriodMs: 200, minionsCountProLaunch: 10 }` |
| Growing launches | `more: { periodMs: 200, minionsCountProLaunchAtStart: 10, multiplier: 2, maxMinionsCountProLaunch: 1000 }` |
| Time frame | `timeframe: { periodInMs: 20, timeFrameInMs: 40000 }` |
| Custom | `define: { count: "…expression…", offsetMs: "…expression…" }` |

`minionsPercentage` is a percentage of `minionsCount`, and the percentages of the stages must sum
to exactly 100: turn "100 users per stage" into `minionsCount` plus percentages, and state the
total back to the user. `resolution` (default 500ms) only when a finer ramp-up is asked.

## Expressions

Expressions are in CEL (Common Expression Language).

- **Options that are expressions** — `verify` (`that`), `filter`, `map`, `returns`, `flatMap`,
  the `using`/`having` of `innerJoin`, `forEach`, the profile `define`… hold the expression itself:
  `verify: input.response.statusCode == 200`. Never wrap them in `{{ }}`;
  `check_scenario.py --describe` marks them "Expression".
- **All the other options** are texts or trees whose `{{ … }}` parts are evaluated:
  `uri: "/orders/{{ input.id }}"`. Quote a value that starts with `{{`. A value made of a single
  `{{ }}` keeps the type of the result; mixed with text, it is a text.
- Texts in CEL take quotes: `returns: "'My order'"`. Compare with `==`, combine with `&&`, `||`.
- Useful functions: `config('key')`, `config('key', default)`, `secret('key')`, `env('NAME')`,
  `duration('1s')`, `toInt`, `toString`, `default(x, y)`, `get(x, 'a.b', default)`, `fromJson`,
  `toJson`, `jsonPath(x, '$.items[*].id')`, `base64`, `uuid()`, `random(1, 6)`, `randomString(8)`,
  `pick([…])`, `lowercase`, `uppercase`, `size`, `map(list, x, …)`.
- The variable `input` is the output of the previous step; `context` (`minionId`, `scenarioName`,
  `stepName`, `stepIterationIndex`) is available in `returns`, `execute`, `mapWithContext` and the
  meters.

An expression using only literals, `config`, `secret` and `env` is constant and evaluated once at
load time; it is the only kind accepted in `minionsCount`, `timeout`, step names and the like.

## Configuration and secrets

Every URL, host, port, credential and tunable is a property declared in
`scenario.configuration` and read with `config('key')`; nothing is hard-coded in a step.

```yaml
configuration:
  target.url: http://localhost:8080                  # short form: the default only
  load.minions: { type: integer, default: 100 }      # string, integer, decimal, boolean, duration
  shop.region: { description: Region of the shop }   # no default: required
  shop.api-token: { secret: true }                   # secret: always required, no type nor default
```

- Read a secret with `secret('shop.api-token')`, never `config`, and never write its value in the
  file: QALIPSIS masks the secrets in logs, events and reports.
- Keys are lowercase words separated by hyphens and dots: `target.base-url`.
- At runtime, the values come from `qalipsis.yml`, `-c key=value`, environment variables, and the
  secrets from `qalipsis.secrets.<key>` (or files mounted by Docker and Kubernetes).

## Connections of the plugins

Write the connection of each plugin once, under `scenario.defaults.<namespace>` (`netty`,
`kafka`, `sql`, `cassandra`, …). A step repeats a connection option only where it differs from
the defaults. `references/plugins/<plugin>.md` has the block of each plugin.

## Data between steps

- Each step receives the output of the previous one as `input`.
- The HTTP, TCP and similar steps forward their input under `input`, the response under
  `response` and the meters under `meters`; `verify` forwards its input unchanged. A value of an
  earlier response is therefore reached through one `.input` per request step in between:
  `input.input.response.body.token` two HTTP steps after the login (the parsers compute these
  paths for you).
- `shelve` saves values for the minion (`shelve: { values: { token: "{{ input.response.body.token }}" } }`)
  and `unshelve: token` reads them back as the output, for values needed far down the chain.
- `split` next to a step declares branches receiving the same output:
  `split: [ [ step, step ], step ]`.
- `innerJoin` correlates the output with the records of another chain (`on: { steps: […] }`),
  `using` and `having` returning the keys of both sides: use it to verify that what was sent over
  HTTP arrives in Kafka, in a database, etc.

## Assertions

```yaml
- verify:
    name: order-accepted
    that:
      - input.response.statusCode == 201
      - expression: input.meters.timeToLastByte < duration('2s')
        message: "Order {{ input.input.id }} took too long"
```

A failed condition marks the step context as exhausted and fails the campaign (unless
`report: { reportErrors: false }`). Keep one `verify` per business check, named after it.

## Options common to every step

`name` (unique, kebab-case: always set it), `timeout`, `iterate: { times: 10, period: 1s }`,
`retry: { backoff: { retries: 3, delay: 500ms } }` or `retry: none`, `tags`, `report`, and for the
plugin steps `monitoring: { events: false, meters: false }` — set `monitoring` only on the steps
for which the user asked to turn something off, with a YAML comment saying why.

## What YAML cannot express

Write the scenario in Kotlin (see `references/kotlin.md`) only when one of these is needed:

- logic beyond the expressions and their functions: custom code, a third-party library, a
  signature algorithm that no function covers, dependency injection;
- a plugin without declarative steps: Mail, Slack, TimescaleDB (its export targets still work);
- the user asks for Kotlin, or extends or fixes an existing Kotlin scenario.
