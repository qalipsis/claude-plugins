---
plugin: kafka
namespace: kafka()
coordinate: io.qalipsis.plugin:qalipsis-plugin-kafka
gradle: apacheKafka()
steps: [consume, produce]
exports: [events, meters]
---

# Apache Kafka plugin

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
