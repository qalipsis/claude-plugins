---
plugin: cassandra
namespace: cassandra()
coordinate: io.qalipsis.plugin:qalipsis-plugin-cassandra
gradle: apacheCassandra()
steps: [poll, save, search]
exports: []
---

# Apache Cassandra plugin

## Defaults block

```kotlin
scenario {
    cassandra().defaults {
        connect {
            servers = listOf(cassandraNode)        // host:port, one per contact point
            keyspace = cassandraKeyspace
            datacenterName = cassandraDatacenter   // required by the driver's load balancing
            // datacenterProfile = DriverProfile.LOCAL
        }
    }
}
```

## Poll (singleton source)

```kotlin
cassandra().poll {
    name = "poll-battery-state"
    query("SELECT deviceid, timestamp, batterylevel FROM battery_state WHERE company = ? ORDER BY timestamp")
    parameters("ACME Inc.")
    tieBreaker {
        name = "timestamp"
        type = GenericType.INSTANT
    }
    pollDelay(Duration.ofSeconds(1))
}.flatten()
```

The tie breaker is mandatory for polling: it is the column the plugin uses to fetch only rows
newer than the last batch, so without it the step re-reads the same rows.

## Save

```kotlin
.cassandra().save {
    name = "save-battery-state"
    table { _, _ -> "battery_state" }
    columns { _, _ -> listOf("company", "deviceid", "timestamp", "batterylevel") }
    rows { _, input ->
        listOf(CassandraSaveRow("'ACME Inc.'", "'${input.deviceId}'", "'${input.timestamp}'", input.batteryLevel))
    }
}
```

`CassandraSaveRow` values are CQL literals, so text values carry their own quotes. That is easy
to get wrong — prefer `search`/`poll` with `parameters` where placeholders are supported.

## Search

```kotlin
.cassandra().search {
    name = "search-battery-state"
    query { _, _ -> "SELECT * FROM battery_state WHERE company = ? AND deviceid = ?" }
    parameters { _, input -> listOf("ACME Inc.", input.deviceId) }
}
```

## Gotchas

- A query that filters on a non-key column needs `ALLOW FILTERING` and will not scale — flag it
  rather than generating it silently.
- Imports: `io.qalipsis.plugins.cassandra.cassandra`, `…cassandra.poll.poll`,
  `…cassandra.save.save`, `…cassandra.search.search`, `…cassandra.configuration.defaults`.
