---
plugin: graphite
namespace: graphite()
coordinate: io.qalipsis.plugin:qalipsis-plugin-graphite
gradle: graphite()
steps: [poll, save]
exports: [events, meters]
---

# Graphite plugin

Graphite is read over HTTP (`/render`) and written over the plaintext or pickle protocol, so
the plugin has two different connection blocks.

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
