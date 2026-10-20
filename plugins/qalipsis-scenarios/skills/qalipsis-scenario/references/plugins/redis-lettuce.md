---
plugin: redis-lettuce
namespace: redisLettuce()
coordinate: io.qalipsis.plugin:qalipsis-plugin-redis-lettuce
gradle: redisLettuce()
steps: [pollScan, pollSscan, pollHscan, pollZscan, save, streamsConsume, streamsProduce]
exports: []
---

# Redis (Lettuce) plugin

## Defaults block

```kotlin
scenario {
    redisLettuce().defaults {
        connection {
            nodes = listOf(redisNode)                       // host:port, several for cluster/sentinel
            database = 0
            redisConnectionType = RedisConnectionType.SINGLE // SINGLE, CLUSTER, SENTINEL
            authPassword = redisPassword
            // authUser = …, masterId = … (sentinel)
        }
    }
}
```

## Poll steps (singleton sources)

One per Redis scan command, chosen by the data structure being read:

| Step | Reads |
|---|---|
| `pollScan` | keys matching a pattern |
| `pollSscan` | members of a set |
| `pollHscan` | fields of a hash |
| `pollZscan` | members of a sorted set |

```kotlin
redisLettuce().pollSscan {
    name = "poll-devices"
    keyOrPattern("battery-state-devices")
    pollDelay(Duration.ofSeconds(1))
}.flatten()
```

## Save

```kotlin
.redisLettuce().save {
    name = "save-battery-state"
    records { _, input ->
        listOf(HashRecord(
            key = "battery:${input.deviceId}",
            value = mapOf("batteryLevel" to input.batteryLevel.toString()),
        ))
    }
}
```

Record types: `HashRecord`, `SetRecord`, `SortedRecord`, `StreamRecord`, `ValueRecord` — pick
the one that matches the structure the system under test reads.

## Streams

```kotlin
redisLettuce().streamsConsume {
    name = "consume-events"
    streamKey("events")
    group("qalipsis")
    offset(RedisLettuceStreamsConsumerOffset.LAST_CONSUMED)
    concurrency(2)
}.flatten()
```

`streamsProduce` publishes with `records { … }` of `StreamRecord`.

## Gotchas

- `pollDelay` too short on a large keyspace turns the scenario into a Redis benchmark; 1 s is a
  sensible default.
- Imports: `io.qalipsis.plugins.redis.lettuce.redisLettuce`, `…redis.lettuce.poll.pollSscan`,
  `…redis.lettuce.save.save`, `…redis.lettuce.streams.consumer.streamsConsume`,
  `…redis.lettuce.streams.producer.streamsProduce`, `…redis.lettuce.configuration.defaults`.
