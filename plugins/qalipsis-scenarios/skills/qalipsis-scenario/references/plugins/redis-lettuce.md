---
plugin: redis-lettuce
namespace: redisLettuce()
coordinate: io.qalipsis.plugin:qalipsis-plugin-redis-lettuce
gradle: redisLettuce()
steps: [pollScan, pollSscan, pollHscan, pollZscan, save, streamsConsume, streamsProduce]
declarative: [redisLettuce.pollScan, redisLettuce.pollSscan, redisLettuce.pollHscan, redisLettuce.pollZscan, redisLettuce.save, redisLettuce.streamsConsume, redisLettuce.streamsProduce]
exports: []
---

# Redis (Lettuce) plugin

## Declarative scenario (YAML)

Steps `redisLettuce.pollScan`, `redisLettuce.pollSscan`, `redisLettuce.pollHscan`, `redisLettuce.pollZscan` and
`redisLettuce.streamsConsume` (singleton sources, start a chain), `redisLettuce.save` and
`redisLettuce.streamsProduce`, defaults under `scenario.defaults.redisLettuce`;
`python3 scripts/check_scenario.py --describe <type>` prints the options of each step.

```yaml
scenario:
  configuration:
    redis.nodes: { default: "localhost:6379", description: Redis node as host:port }
    redis.username: { default: default, description: ACL user of Redis }
    redis.password: { secret: true }
  defaults:
    redisLettuce:
      connection:
        nodes: [ "{{ config('redis.nodes') }}" ]
        redisConnectionType: SINGLE      # SINGLE, CLUSTER or SENTINEL (with masterId)
        database: 0
        authUser: "{{ config('redis.username') }}"
        authPassword: "{{ secret('redis.password') }}"
```

```yaml
load:
  - returns: { value: { id: 42, name: alice, score: 12.5 } }
  - redisLettuce.save:
      name: save-user
      records:                           # type: SET (default), SADD, HSET or ZADD (with score)
        - { key: "user-{{ input.id }}", value: "{{ input.name }}" }
        - { type: HSET, key: "user-{{ input.id }}-profile", value: { name: "{{ input.name }}" } }
        - { type: ZADD, key: scores, score: "{{ input.score }}", value: "{{ input.name }}" }
  - verify: input.sendingFailures.size() == 0 && input.meters.sentBytes > 0
  - redisLettuce.streamsProduce:
      name: produce-user-event
      records:
        - key: user-events
          value: { id: "{{ input.input.id }}", event: saved }
  - verify: input.meters.sentBytes > 0
```

```yaml
  - redisLettuce.streamsConsume:
      name: consume-user-events
      streamKey: user-events
      group: qalipsis-consumers
      offset: FROM_BEGINNING             # FROM_BEGINNING, LAST_CONSUMED or LATEST
      concurrency: 2
      flatten: true
  - verify: input.streamKey == 'user-events' && input.value['event'] == 'saved'
```

- Poll and streams-consume steps forward one batch (`input.records`, `input.meters`) unless `flatten: true`,
  which forwards each record with its `value`: a key name (`pollScan`), a set member (`pollSscan`),
  `first`/`second` = field/value (`pollHscan`) or score/member (`pollZscan`), the map of the entry's fields
  (`streamsConsume`, with `id` and `streamKey`).
- `redisLettuce.save` and `redisLettuce.streamsProduce` forward `input.input`, `input.sendingFailures` and
  `input.meters` (`bytesToBeSent`, `sentBytes`).
- A `connection` on a step overrides only the options it sets on top of the defaults.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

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
