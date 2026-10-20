---
plugin: sql
namespace: sql()
coordinate: io.qalipsis.plugin:qalipsis-plugin-sql
gradle: sql()
steps: [poll, save, search]
exports: []
---

# SQL plugin (JDBC)

New in 0.18.x and the right choice for relational databases (PostgreSQL, MySQL, MariaDB,
TimescaleDB as PostgreSQL). `r2dbc-jasync` remains for the reactive driver.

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
