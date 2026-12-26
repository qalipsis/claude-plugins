---
plugin: influxdb
namespace: influxdb()
coordinate: io.qalipsis.plugin:qalipsis-plugin-influxdb
gradle: influxDb()
steps: [poll, save, search]
declarative: [influxdb.poll, influxdb.save, influxdb.search]
exports: [events, meters]
---

# InfluxDB plugin

## Declarative scenario (YAML)

Step types `influxdb.poll`, `influxdb.save` and `influxdb.search`, connection under
`scenario.defaults.influxdb`; `python3 scripts/check_scenario.py --describe <type>` prints the
options of each step.

```yaml
scenario:
  configuration:
    influxdb.url: { default: "http://localhost:8086", description: URL of the InfluxDB server }
    influxdb.bucket: { default: iot, description: Bucket of the data }
    influxdb.org: { default: qalipsis, description: Organization of the bucket }
    influxdb.user: { default: qalipsis, description: User of the basic authentication }
    influxdb.password: { secret: true, description: Password of the user }
  defaults:
    influxdb:
      connect:
        url: "{{ config('influxdb.url') }}"
        bucket: "{{ config('influxdb.bucket') }}"
        org: "{{ config('influxdb.org') }}"
        user: "{{ config('influxdb.user') }}"
        password: "{{ secret('influxdb.password') }}"
```

```yaml
load:
  - influxdb.poll:
      name: poll-battery-state
      query: >-
        from(bucket: "iot") |> range(start: -15m)
        |> filter(fn: (r) => r._measurement == "battery_state")
      pollDelay: 1s
      flatten: true
  - verify:
      name: battery-level-positive
      that: input.values['_value'] > 0 && input.values['device_id'] != null
```

Save one point for each item of a list, then search them:

```yaml
load:
  - returns:
      name: build-battery-levels
      value:
        deviceId: "device-{{ context.minionId }}"
        readings: [ { level: 80, ago: 3s }, { level: 79, ago: 2s }, { level: 78, ago: 1s } ]
  - influxdb.save:
      name: save-battery-levels
      precision: ms
      forEach: input.readings
      as: reading
      record:
        measurement: battery_state
        tags: { device_id: "{{ input.deviceId }}" }
        fields: { battery_level: "{{ reading.level }}" }
        time: "{{ minus(now(), reading.ago) }}"   # distinct times, or the points overwrite each other
  - verify:
      name: battery-levels-saved
      that: input.meters.savedPoints == 3
  - influxdb.search:
      name: search-battery-levels
      query: >-
        from(bucket: "iot") |> range(start: -1h)
        |> filter(fn: (r) => r._measurement == "battery_state" and r.device_id == "{{ input.input.deviceId }}")
  - verify:
      name: battery-levels-found
      that:
        - input.meters.fetchedRecords >= 3
        - all(input.results, r, r.values['device_id'] == input.input.input.deviceId)
```

- `poll` gives `input.results` (a list of `FluxRecord`) and `input.meters` (`fetchedRecords`,
  `timeToResult`), or each record apart with `flatten: true`. A record exposes `values` (every
  column by name: `_value`, `_time`, `_measurement`, the tags), `value`, `field`, `measurement`
  and `time`; read columns as `input.values['_value']`.
- `save` gives `input.input`, the saved points and `input.meters` (`savedPoints`,
  `timeToResult`); `bucket`, `org` and `precision` (default `NS`) can be set on the step.
- `search` gives `input.input`, `input.results` and `input.meters`; the Flux query is a
  template, so `{{ }}` is allowed in it (it is not an expression option).

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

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
