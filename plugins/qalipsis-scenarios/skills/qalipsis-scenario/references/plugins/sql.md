---
plugin: sql
namespace: sql()
coordinate: io.qalipsis.plugin:qalipsis-plugin-sql
gradle: sql()
steps: [poll, save, search]
declarative: [sql.poll, sql.save, sql.search]
exports: []
---

# SQL plugin (JDBC)

New in 0.18.x and the right choice for relational databases (PostgreSQL, MySQL, MariaDB,
TimescaleDB as PostgreSQL). `r2dbc-jasync` remains for the reactive driver.

## Declarative scenario (YAML)

Steps `sql.poll` (singleton source, starts a chain), `sql.save` and `sql.search`, defaults under
`scenario.defaults.sql`; `python3 scripts/check_scenario.py --describe <type>` prints the options of each step.

```yaml
scenario:
  configuration:
    sql.host: { default: localhost, description: Host of the database }
    sql.port: { type: integer, default: 5432, description: Port of the database }
    sql.database: { default: qalipsis, description: Name of the database }
    sql.username: { default: qalipsis, description: User of the database }
    sql.password: { secret: true }
  defaults:
    sql:
      protocol: POSTGRESQL               # POSTGRESQL, MARIADB, MYSQL, MSSQL or ORACLE
      connection:
        host: "{{ config('sql.host') }}"
        port: "{{ config('sql.port') }}"
        database: "{{ config('sql.database') }}"
        username: "{{ config('sql.username') }}"
        password: "{{ secret('sql.password') }}"
        maxSize: 10                      # connections in the pool, defaults to 1
```

```yaml
load:
  - returns:
      value:
        action: IN
        entries:
          - { timestamp: "2026-10-20T12:34:21Z", username: alice, enabled: true }
          - { timestamp: "2026-10-20T12:44:10Z", username: john, enabled: false }
  - sql.save:
      name: save-entries
      table: buildingentries
      columns: [ timestamp, action, username, enabled ]
      forEach: input.entries             # or records: [ { values: [...] } ]
      as: entry
      record:
        values: [ "{{ toInstant(entry.timestamp) }}", "{{ input.action }}", "{{ entry.username }}", "{{ entry.enabled }}" ]
  - verify: input.sqlSaveStepMeters.successSavedDocuments == input.input.entries.size()
  - sql.search:
      name: search-disabled-entries
      query: select username, "timestamp" from buildingentries where action = ? and enabled = ? order by username
      parameters: [ "{{ input.input.action }}", false ]
  - verify:
      - input.records.size() > 0
      - input.records[0].value.username != ''
```

```yaml
  - sql.poll:
      name: poll-new-events
      query: select id, device, eventname from events where device <> ? order by id   # first ORDER BY column = tie-breaker
      parameters: [ "Truck #1" ]
      pollDelay: 1s                      # required
      flatten: true
  - verify: input.value.device != ''
```

- Rows are `{ ordinal, value }`, `value` being a map by column name **in lower case**: `input.records[i].value.x`
  (`sql.search`, `sql.poll` without `flatten`), `input.value.x` (`sql.poll` with `flatten: true`).
- `sql.save` forwards `input.input`, `input.resultIds` and `input.sqlSaveStepMeters` (`totalDocuments`,
  `successSavedDocuments`, `timeToResponse`); `sql.search` forwards `input.input`, `input.records` and
  `input.meters` (`recordsCounter`, `timeToResponse`).
- Placeholders are always `?`, converted to the dialect; table and column names are quoted, hence case-sensitive.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

## Defaults block

```kotlin
scenario {
    sql().defaults {
        protocol(Protocol.POSTGRESQL)
        connection {
            host = jdbcHost
            port = jdbcPort
            database = jdbcDatabase
            username = jdbcUsername
            password = jdbcPassword
        }
    }
}
```

`Protocol` is `io.qalipsis.plugins.sql.dialect.Protocol`: `POSTGRESQL`, `MYSQL`, `MARIADB`.

## Poll (singleton source)

```kotlin
sql().poll {
    name = "poll-new-events"
    query("""
        select id, device, eventname
        from events
        where device <> ?
        order by id
    """.trimIndent())
    parameters("Truck #1")
    pollDelay(Duration.ofSeconds(1))
}.flatten()
```

Each record is a `Map<String, Any?>` keyed by column name, reachable as `value["column"]`.
`flatten()` emits one row at a time instead of batches.

## Save

```kotlin
.sql().save {
    name = "save-entry"
    tableName { _, _ -> "building_entries" }
    columns { _, _ -> listOf("timestamp", "action", "username", "enabled") }
    values { _, input -> listOf(SqlSaveRecord(input.timestamp, input.action, input.username, input.enabled)) }
}
```

## Search

```kotlin
.sql().search {
    name = "search-entries"
    query { _, _ -> "select id, username from building_entries where action = ? and enabled = ?" }
    parameters { _, input -> listOf(input.action, input.enabled) }
}
```

## Gotchas

- Always use `?` placeholders with `parameters`, never string interpolation: a generated
  scenario that concatenates SQL is both slower (no statement reuse) and unsafe.
- An `order by` on a stable column is required for a poll step to make progress.
- The database driver is not bundled: add it to the project's dependencies
  (`org.postgresql:postgresql`, …) and say so in the deliverable.
- Imports: `io.qalipsis.plugins.sql.sql`, `…sql.poll.poll`, `…sql.save.save`,
  `…sql.search.search`, `…sql.configuration.defaults`, `…sql.dialect.Protocol`.
