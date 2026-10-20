---
plugin: influxdb
namespace: influxdb()
coordinate: io.qalipsis.plugin:qalipsis-plugin-influxdb
gradle: influxDb()
steps: [poll, save, search]
exports: [events, meters]
---

# InfluxDB plugin

## Defaults block

```kotlin
scenario {
    influxdb().defaults {
        connect {
            server(url = influxUrl, bucket = influxBucket, org = influxOrg)
            basic(user = influxUser, password = influxPassword)
            enableGzip()
        }
    }
}
```

## Poll (singleton source)

```kotlin
influxdb().poll {
    name = "poll-battery-state"
    query("""
        from(bucket:"iot")
            |> range(start: -15m)
            |> filter(fn: (r) => r._measurement == "battery_state")
    """.trimIndent())
    pollDelay(Duration.ofSeconds(1))
}.flatten()
```

## Save

```kotlin
.influxdb().save {
    name = "save-battery-state"
    query {
        bucket = { _, _ -> influxBucket }
        organization = { _, _ -> influxOrg }
        points = { _, input ->
            listOf(Point.measurement("battery_state")
                .addField("battery_level", input.batteryLevel)
                .addTag("device_id", input.deviceId))
        }
    }
}
```

## Search

```kotlin
.influxdb().search {
    name = "search-battery-state"
    query { _, input -> """from(bucket:"iot") |> range(start: -1h) |> filter(fn: (r) => r.device_id == "${input.deviceId}")""" }
}
```

## Exporting events and meters to InfluxDB

```yaml
events:
  export:
    enabled: true
    influxdb:
      enabled: true
      url: http://localhost:8086
      bucket: qalipsis-events
      org: qalipsis
meters:
  export:
    enabled: true
    influxdb:
      enabled: true
      uri: http://localhost:8086
      db: qalipsis-meters
```

## Gotchas

- Queries are Flux, not InfluxQL, in InfluxDB 2.x.
- The token or password is a required, defaultless property.
- Imports: `io.qalipsis.plugins.influxdb.influxdb`, `…influxdb.poll.poll`,
  `…influxdb.save.save`, `…influxdb.search.search`, `…influxdb.configuration.defaults`.
