---
plugin: cassandra
namespace: cassandra()
coordinate: io.qalipsis.plugin:qalipsis-plugin-cassandra
gradle: apacheCassandra()
steps: [poll, save, search]
declarative: [cassandra.poll, cassandra.save, cassandra.search]
exports: []
---

# Apache Cassandra plugin

## Declarative scenario (YAML)

Step types `cassandra.poll`, `cassandra.save` and `cassandra.search`, connection under
`scenario.defaults.cassandra`; `python3 scripts/check_scenario.py --describe <type>` prints the
options of each step.

```yaml
scenario:
  configuration:
    cassandra.servers: { default: "localhost:9042", description: Contact point of the cluster (host:port) }
    cassandra.keyspace: { default: iot, description: Keyspace of the tables }
    cassandra.datacenter: { default: datacenter1, description: Local datacenter of the driver }
  defaults:
    cassandra:
      connect:
        servers: [ "{{ config('cassandra.servers') }}" ]
        keyspace: "{{ config('cassandra.keyspace') }}"
        datacenterName: "{{ config('cassandra.datacenter') }}"
```

Poll the rows saved by the tested system (the poll starts a chain):

```yaml
load:
  - cassandra.poll:
      name: poll-battery-state
      query: SELECT deviceid, timestamp, batterylevel FROM battery_state WHERE company = ? ORDER BY timestamp
      parameters: [ "ACME Inc." ]
      tieBreaker: { name: timestamp, type: timestamp }   # first ORDER BY column, with its CQL type
      pollDelay: 1s
      flatten: true                                      # one record per minion instead of a batch per poll
  - verify:
      name: battery-level-in-range
      that: input.value.batterylevel >= 0 && input.value.batterylevel <= 100
```

Save one row for each item of a list, then search them:

```yaml
load:
  - returns:
      name: build-battery-states
      value:
        deviceId: "device-{{ context.minionId }}"
        readings: [ { level: 80, ago: 2s }, { level: 79, ago: 1s } ]
  - cassandra.save:
      name: save-battery-states
      table: battery_state
      columns: [ company, deviceid, timestamp, batterylevel ]
      forEach: input.readings                            # one row per item, named with `as`
      as: reading
      record:
        values: [ "ACME Inc.", "{{ input.deviceId }}", "{{ minus(now(), reading.ago) }}", "{{ reading.level }}" ]
  - verify:
      name: battery-states-saved
      that: input.meters.savedDocuments == 2 && input.meters.failedDocuments == 0
  - cassandra.search:
      name: search-battery-states
      query: SELECT * FROM battery_state WHERE company = ? AND deviceid = ?
      parameters: [ "ACME Inc.", "{{ input.input.deviceId }}" ]   # input.input: the input of the save
  - verify:
      name: battery-states-found
      that:
        - input.records.size() == 2
        - all(input.records, r, r.value.batterylevel > 0)
```

- `poll` without `flatten` gives one batch per poll: `input.records` and `input.meters`
  (`recordsCount`, `timeToResponse`); with `flatten: true`, each record apart. A record has the
  row in `value` (map by column name), `offset`, `source` (keyspace) and `receivedTimestamp`.
- `tieBreaker.type` is a CQL type name (`timestamp`, `bigint`, `text`…); do not add the
  tie-breaker to `parameters`, the plugin does.
- `save` gives `input.input` (its own input) and `input.meters` (`recordsToBeSent`,
  `savedDocuments`, `failedDocuments`, `timeToSuccess`); write timestamps with `toInstant()` or
  `now()`/`minus()`. Use either literal `records: [ { values: [...] } ]` or `forEach`/`record`.
- `search` gives `input.input`, `input.records` (same fields as the poll records) and `input.meters`.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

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
