# Monitoring: events, meters and error reporting (0.19.a)

## Nothing to generate by default

Every plugin step records its events **and** meters by default, and reports its errors
(`reportErrors` defaults to `true`). So a generated scenario contains no `monitoring` and no
`report` option at all: they would be noise hiding the lines that matter.

## Turning something off

Only when the user explicitly asks, and only on the step concerned, with a comment saying why:

```yaml
- netty.httpWith:
    name: poll-status
    step: open-session
    # Meters off: this polling step would flood the time-series database.
    monitoring: { meters: false }
    report: { reportErrors: false }
    request: /status
```

`monitoring` accepts `events` and `meters`, `report` accepts `reportErrors` only; the core steps
(`map`, `verify`, …) accept `report` but have no `monitoring`. In Kotlin:

```kotlin
.netty().httpWith("open-session") {
    name = "poll-status"
    // Meters off: this polling step would flood the time-series database.
    monitoring { meters = false }
    report { reportErrors = false }
    request { _, _ -> simple(HttpMethod.GET, "/status") }
}
```

`monitoring { }` accepts `events`, `meters`, `all()` and `off()`. `report { }` accepts
`reportErrors` only. On core steps (`map`, `verify`, …) both live inside `.configure { }`.

Ask the opt-out question once, in the monitoring phase, and move on: a scenario where every
step carries flags is unreadable, and the overhead only matters for very high-frequency steps.

## Global export switches

Recording a step's events and meters is separate from exporting them. Exporting is off unless
the campaign enables it in `qalipsis.yml`:

```yaml
events:
  export:
    enabled: true
meters:
  export:
    enabled: true
```

With `events.export.enabled: false` (the default), the recorded events go nowhere — which is
why the observability question matters even though monitoring is already on.

Each target then has its own namespace under `events.export.<target>` and
`meters.export.<target>`, always with an `enabled` flag. Run
`python3 scripts/list_exporters.py` for the list of documented targets; the per-target keys are
in that plugin's reference file.

`events.export.slf4j.enabled: true` writes the events to the log file instead of a database.
It is the cheapest way to see events locally, with no extra plugin.

## Event severity

```yaml
events:
  root: WARN          # default severity
  level:
    io.qalipsis.plugins.http: DEBUG   # per-logger override, like logback
```

Severities follow the logging model: `TRACE`, `DEBUG`, `INFO`, `WARN`, `ERROR`. Lowering the
root severity on a high-load campaign produces a very large number of events — suggest a
per-package override instead.

## Factory tags

Tags are added to every exported event and meter, which is what makes a dashboard able to
separate environments, teams or runs:

```yaml
factory:
  tags:
    environment: staging
    team: checkout
    project: webshop
```

Ask for them when the user exports anywhere, skip them otherwise.
