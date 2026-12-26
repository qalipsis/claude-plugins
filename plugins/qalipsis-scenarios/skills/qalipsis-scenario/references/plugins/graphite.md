---
plugin: graphite
namespace: graphite()
coordinate: io.qalipsis.plugin:qalipsis-plugin-graphite
gradle: graphite()
steps: [poll, save]
declarative: [graphite.poll, graphite.save]
exports: [events, meters]
---

# Graphite plugin

Graphite is read over HTTP (`/render`) and written over the plaintext or pickle protocol, so
the plugin has two different connection blocks.

## Declarative scenario (YAML)

Step types `graphite.poll` and `graphite.save`, connections under `scenario.defaults.graphite`
(`pollConnection` for the render API, `saveConnection` for the plaintext or pickle protocol; a
step overrides them with `connect`); `python3 scripts/check_scenario.py --describe <type>` prints
the options of each step.

```yaml
scenario:
  configuration:
    graphite.render-url: { default: "http://localhost:8080/render", description: URL of the render API of Graphite-web }
    graphite.username: { default: qalipsis, description: User of the render API }
    graphite.password: { secret: true, description: Password of the user }
    graphite.host: { default: localhost, description: Host receiving the data points }
    graphite.port: { type: integer, default: 2003, description: Port of the plaintext or pickle protocol }
  defaults:
    graphite:
      pollConnection:                                    # used by graphite.poll
        url: "{{ config('graphite.render-url') }}"
        username: "{{ config('graphite.username') }}"
        password: "{{ secret('graphite.password') }}"
      saveConnection:                                    # used by graphite.save
        host: "{{ config('graphite.host') }}"
        port: "{{ config('graphite.port') }}"
        protocol: plaintext
```

```yaml
load:
  - graphite.poll:
      name: poll-battery-series
      query: { targets: [ "device.battery-state.*" ], from: -10min }
      pollDelay: 1s
  - flatten: { name: one-series-at-a-time }               # the poll gives the list of series under results
  - verify:
      name: series-have-points
      that: input.target.startsWith('device.battery-state.') && size(input.dataPoints) > 0
```

```yaml
load:
  - returns:
      name: build-battery-levels
      value:
        deviceId: "device-{{ context.minionId }}"
        readings: [ { level: 80, ago: 3s }, { level: 79, ago: 2s }, { level: 78, ago: 1s } ]
  - graphite.save:
      name: save-battery-levels
      forEach: input.readings
      as: reading
      record:
        path: "device.battery-state.{{ input.deviceId }}"
        value: "{{ reading.level }}"
        timestamp: "{{ toMillis(minus(now(), reading.ago)) }}"
        tags: { company: acme }
  - verify:
      name: battery-levels-saved
      that: input.meters.savedMessages == 3
```

- `poll` gives `input.results` (series with `target`, `tags` and `dataPoints`, each point with
  `value` and `timestamp`) and `input.meters` (`fetchedRecords`, `timeToResult`); add a
  `flatten` step to process the series one by one. `query` also accepts `seriesByTag`,
  `noNullPoints`.
- `save` gives `input.input` and `input.meters` (`savedMessages`, `timeToResult`); use literal
  `records` or `forEach`/`record`.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

## Defaults block

```kotlin
scenario {
    graphite().defaults {
        pollConnection { server(graphiteRenderUrl) }      // http://host:8080
        saveConnection { server(graphiteHost, 2003) }     // carbon host + port
    }
}
```

## Poll (singleton source)

```kotlin
graphite().poll {
    name = "poll-battery-metrics"
    query(
        GraphiteQuery("device.battery-state.*")
            .from(GraphiteMetricsTime(2, GraphiteMetricsTimeSignUnit.MINUS, GraphiteMetricsTimeUnit.DAYS))
            .noNullPoints(true)
    )
    pollDelay(Duration.ofSeconds(1))
    broadcast(123, Duration.ofSeconds(20))   // buffer size + idle timeout for the minions
}.flatten()
```

## Save

```kotlin
.graphite().save {
    name = "save-battery-metric"
    records { _, input ->
        listOf(GraphiteRecord(
            metricPath = "device.battery-state.${input.deviceId.lowercase()}",
            value = input.batteryLevel,
            timestamp = input.timestamp,
        ))
    }
}
```

`connect { protocol(GraphiteProtocol.PICKLE) }` switches from the plaintext protocol to pickle,
which is cheaper for high volumes.

## Exporting events and meters to Graphite

```yaml
events:
  export:
    enabled: true
    graphite:
      enabled: true
      host: localhost
      port: 2003
meters:
  export:
    enabled: true
    graphite:
      enabled: true
      host: localhost
      port: 2003
```

## Gotchas

- Metric paths are dot-separated and have no escaping: lowercase and sanitize the dynamic part.
- Imports: `io.qalipsis.plugins.graphite.graphite`, `…graphite.poll.poll`,
  `…graphite.save.save`, `…graphite.configuration.defaults`.
