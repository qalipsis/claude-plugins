# qalipsis.yml conventions

`qalipsis.yml` sits in the working directory (or a `config/` subdirectory) and supplies the
scenario's properties plus the campaign's logging, export and reporting configuration.

## Structure to generate

```yaml
# 1. Scenario properties — one entry per @Property of the scenario
http:
  base-url: http://localhost:8080
oauth:
  client-id: load-test
  client-secret: ${OAUTH_CLIENT_SECRET}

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

- **One entry per property.** Every `@Property` of the scenario appears here with the default
  the user confirmed. A property whose value only exists in CI belongs here with the
  environment-variable placeholder, not with a fake value.
- **Secrets are placeholders.** Write `${OAUTH_CLIENT_SECRET}`, never the secret. An environment
  variable overrides any value in this file, and `@Property` without `orElse` fails fast when
  neither is set.
- **Nothing about exporting when no target was chosen.** No `events.export`, no `meters.export`,
  no `factory.tags`.
- **`console-live` off for CI.** It is on by default and fails in a headless environment.
- **Kebab-case keys.** `http.base-url` maps to `HTTP_BASE_URL` as an environment variable and to
  `-c http-base-url=…` on the command line; a camelCase key breaks that mapping.

## Precedence

Command line (`-c key=value`) > environment variable > `qalipsis.yml` > `@Property(orElse)`.
State this to the user when they ask how to override a value in CI.
