---
plugin: r2dbc-jasync
namespace: r2dbcJasync()
coordinate: io.qalipsis.plugin:qalipsis-plugin-r2dbc-jasync
gradle: r2dbcJasync()
steps: [poll, save, search]
exports: []
---

# R2DBC jasync plugin (reactive PostgreSQL / MySQL)

Non-blocking driver for PostgreSQL and MySQL. The `sql` plugin (`plugins/sql.md`) is the newer,
JDBC-based alternative and supports more dialects; prefer `sql` unless the user wants the
reactive driver or already uses it.

## Defaults block

```kotlin
scenario {
    r2dbcJasync().defaults {
        protocol(Protocol.POSTGRESQL)        // io.qalipsis.plugins.r2dbc.jasync.dialect.Protocol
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

## Poll (singleton source)

```kotlin
r2dbcJasync().poll {
    name = "poll-battery-state"
    query("""SELECT * FROM battery_state WHERE device_id <> ? ORDER BY "timestamp" ASC""")
    parameters("truck-1")
    pollDelay(Duration.ofSeconds(1))
}.flatten()
```

## Save and search

```kotlin
.r2dbcJasync().save {
    name = "save-battery-state"
    tableName { _, _ -> "battery_state" }
    columns { _, _ -> listOf("device_id", "timestamp", "battery_level") }
    values { _, input -> listOf(JasyncSaveRecord(input.deviceId, input.timestamp.epochSecond, input.batteryLevel)) }
}

.r2dbcJasync().search {
    name = "search-battery-state"
    query { _, _ -> "SELECT * FROM battery_state WHERE device_id = ?" }
    parameters { _, input -> listOf(input.deviceId) }
}
```

## Gotchas

- Quote column names that are SQL keywords (`"timestamp"`).
- Records are `Map<String, Any?>` keyed by column name.
- Imports: `io.qalipsis.plugins.r2dbc.jasync.r2dbcJasync`, `…r2dbc.jasync.poll.poll`,
  `…r2dbc.jasync.save.save`, `…r2dbc.jasync.search.search`,
  `…r2dbc.jasync.configuration.defaults`, `…r2dbc.jasync.dialect.Protocol`.
