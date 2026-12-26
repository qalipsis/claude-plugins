---
plugin: timescaledb
namespace: none
coordinate: io.qalipsis.plugin:qalipsis-plugin-timescaledb
gradle: timescaleDb()
steps: []
declarative: []
exports: [events, meters]
---

# TimescaleDB plugin — events and meters export only

This plugin has no step, in declarative scenarios as in Kotlin: its export targets are configured in qalipsis.yml whatever the format of the scenario.

This plugin has **no scenario steps**. It stores the campaign's events and meters in
TimescaleDB (PostgreSQL) and serves them back to the GUI and REST API as time series. To read
or write business data in PostgreSQL from a scenario, use the `sql` plugin
(`plugins/sql.md`) with `protocol: POSTGRESQL` (`Protocol.POSTGRESQL` in Kotlin).

## Exporting events and meters

```yaml
events:
  export:
    enabled: true
    timescaledb:
      enabled: true
      host: localhost
      port: 5432
      database: qalipsis
      schema: events
      username: qalipsis
      password: ${TIMESCALEDB_PASSWORD}
meters:
  export:
    enabled: true
    timescaledb:
      enabled: true
      host: localhost
      port: 5432
      database: qalipsis
      schema: meters
      username: qalipsis
      password: ${TIMESCALEDB_PASSWORD}
```

## Serving the data back

`events.provider.timescaledb.enabled` and `meters.provider.timescaledb.enabled` let the Head
read the stored series for reports and dashboards. They are a Head-side setting, so mention
them only when the user runs a cluster rather than a standalone campaign.

The schemas are created and migrated by Liquibase at start-up; the database user therefore
needs DDL rights on first run.
