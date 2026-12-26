---
plugin: kafka
namespace: kafka()
coordinate: io.qalipsis.plugin:qalipsis-plugin-kafka
gradle: apacheKafka()
steps: [consume, produce]
declarative: [kafka.consume, kafka.produce]
exports: [events, meters]
---

# Apache Kafka plugin

## Declarative scenario (YAML)

Steps `kafka.consume` (singleton source, starts a chain) and `kafka.produce`, defaults under
`scenario.defaults.kafka`; `python3 scripts/check_scenario.py --describe <type>` prints the options of each step.

```yaml
scenario:
  configuration:
    kafka.bootstrap: { default: "localhost:9092", description: Bootstrap servers of the Kafka cluster }
    kafka.group: { default: qalipsis-orders, description: Consumer group }
  defaults:
    kafka:
      bootstrap: "{{ config('kafka.bootstrap') }}"
```

```yaml
load:
  - kafka.consume:
      name: consume-orders
      topics: [ orders ]                 # or topicsPattern: "orders-.*"
      groupId: "{{ config('kafka.group') }}"
      offsetReset: EARLIEST
      pollTimeout: 250ms
      keyDeserializer: string            # string, bytes, int, long, ..., uuid, json
      valueDeserializer: json
      flatten: true
  - verify:
      - input.record.value.status == 'ACCEPTED'
      - input.record.topic == 'orders'
```

```yaml
  - kafka.produce:
      name: produce-orders
      clientName: qalipsis-producer
      keySerializer: string
      valueSerializer: json
      forEach: input.orders              # one record per item; or a fixed list under `records`
      as: order
      record:
        topic: orders
        key: "{{ order.id }}"
        value: "{{ order }}"
        headers: { minion: "{{ context.minionId }}" }
  - verify: input.metrics.recordsCount == 2 && input.metrics.valuesBytesSent > 0
```

- `kafka.consume` without `flatten` forwards one batch per poll: `input.records` and `input.meters`
  (`recordsCount`, `keysBytesReceived`, `valuesBytesReceived`); with `flatten: true`, one `input.record`
  per record, with `topic`, `partition`, `offset`, `receivedTimestamp`, `headers`, `key`, `value`.
- Keys and values default to `bytes`: set `keyDeserializer` / `valueDeserializer` (and the serializers on
  `kafka.produce`), `json` giving maps whose fields CEL reads directly.
- `kafka.produce` forwards its input under `input.input` and its meters under `input.metrics` (not `meters`):
  `recordsCount`, `keysBytesSent`, `valuesBytesSent`.
- A consumer is a singleton: put it first in `load` or inside the `on.steps` of an `innerJoin`.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

## Defaults block

```kotlin
scenario {
    kafka().defaults {
        bootstrap(kafkaBootstrap)                              // vararg of host:port
        properties("security.protocol" to "PLAINTEXT")
    }
}
```

## Consume (singleton source)

```kotlin
.kafka().consume {
    name = "consume-orders"
    topics("orders", "orders-retry")      // or topicsPattern(Pattern.compile("orders-.*"))
    groupId("qalipsis-orders")
    pollTimeout(Duration.ofMillis(250))
    offsetReset(OffsetResetStrategy.EARLIEST)
    maxPolledRecords(1000)
    concurrency(2)
}
.flatten(Serdes.Integer().deserializer(), Serdes.String().deserializer())
.map { it.record.value }
.filterNotNull()
```

`consume` emits batches; `flatten(keyDeserializer, valueDeserializer)` turns them into single
records, and `deserialize(…)` keeps the batch shape. Records expose `record.key`,
`record.value`, `record.offset`, `record.receivedTimestamp` — the last one is what you compare
against the producer's timestamp to measure end-to-end latency.

As a consumer is a singleton step, it belongs either on a non-injected branch or inside the
`on { }` block of an `innerJoin`.

## Produce

```kotlin
.kafka().produce(Serdes.Integer().serializer(), Serdes.String().serializer()) {
    name = "produce-orders"
    clientName("qalipsis-producer")
    records { stepContext, input ->
        listOf(KafkaProducerRecord(topic = "orders", key = input.id, value = input.payload))
    }
}
```

`jsonSerde<MyType>()` (import `io.qalipsis.plugins.kafka.serdes.jsonSerde`) gives a Jackson
serde for data classes, which saves writing a serializer by hand.

## Exporting events and meters to Kafka

```yaml
events:
  export:
    enabled: true
    kafka:
      enabled: true
      bootstrap: localhost:9092
      topic: qalipsis-events
meters:
  export:
    enabled: true
    kafka:
      enabled: true
      bootstrap: localhost:9092
      topic: qalipsis-meters
```

## Gotchas

- Consumer `groupId` must be stable across runs if the user wants to resume, unique if they
  want to replay from the beginning every time: ask which, then set `offsetReset` accordingly.
- `concurrency(n)` creates n consumers in the same group — never more than the partition count.
- Imports: `io.qalipsis.plugins.kafka.kafka`, `…kafka.consumer.consume`,
  `…kafka.producer.produce`, `…kafka.configuration.defaults`, `…kafka.serdes.jsonSerde`.
