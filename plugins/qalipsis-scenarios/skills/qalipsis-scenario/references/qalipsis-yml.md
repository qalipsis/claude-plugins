# qalipsis.yml conventions

`qalipsis.yml` sits in the working directory (or a `config/` subdirectory) and supplies the
values of the scenario's configuration and secrets, plus the campaign's logging, export and
reporting configuration.

## Structure to generate

```yaml
# 1. Scenario configuration — the properties without default, and the secrets
oauth:
  client-id: ${OAUTH_CLIENT_ID}
qalipsis:
  secrets:
    oauth.client-secret: ${OAUTH_CLIENT_SECRET}

# 2. Logging
logging:
  console: true
  root: WARN
  level:
    io.qalipsis: INFO

# 3. Events and meters (only when the user chose a target)
events:
  root: WARN
  export:
    enabled: true
    elasticsearch:
      enabled: true
      urls: http://localhost:9200
      index: qalipsis-events
meters:
  export:
    enabled: true
    graphite:
      enabled: true
      host: localhost
      port: 2003

# 4. Factory tags, when exporting
factory:
  tags:
    environment: staging

# 5. Report publication
report:
  export:
    console-live:
      enabled: true
    html:
      enabled: true
      folder: ./build/reports/qalipsis/html
```

Keys may be nested or flat (`http.base-url: …`); nested is easier to read and to diff. The same
key must not appear twice in the file — a duplicate silently overrides or fails the start-up.

## Rules

- **The defaults live in the scenario.** A property declared with a `default` in
  `scenario.configuration` needs no entry here; add one only when the user wants another value for
  this campaign. Every property declared **without** default has an entry, with the
  environment-variable placeholder when its value only exists in CI — never a fake value.
- **Secrets are placeholders under `qalipsis.secrets`.** Every secret of the scenario appears as
  `qalipsis.secrets.<key>: ${ENV_VAR}`, never with its value. A missing secret stops the loading
  of the scenario. In a Kotlin scenario too, a secret (a `@ScenarioParameter` of type `Secret`)
  is written as `qalipsis.secrets.<key>: ${ENV_VAR}`.
- **Nothing about exporting when no target was chosen.** No `events.export`, no `meters.export`,
  no `factory.tags`.
- **`console-live` off for CI.** It is on by default and fails in a headless environment.
- **Kebab-case keys.** `http.base-url` maps to `HTTP_BASE_URL` as an environment variable and to
  `-c http-base-url=…` on the command line; a camelCase key breaks that mapping.

## Precedence

Command line (`-c key=value`) > environment variable > `qalipsis.yml` > the `default` declared in
the scenario (`@ScenarioParameter(defaultValue)` in Kotlin).
State this to the user when they ask how to override a value in CI.
