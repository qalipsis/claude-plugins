---
plugin: rabbitmq
namespace: rabbitmq()
coordinate: io.qalipsis.plugin:qalipsis-plugin-rabbitmq
gradle: rabbitMq()
steps: [consume, produce]
exports: []
---

# RabbitMQ plugin

## Defaults block

```kotlin
scenario {
    rabbitmq().defaults {
        connection {
            host = rabbitHost
            port = rabbitPort
            username = rabbitUsername
            password = rabbitPassword
            // virtualHost = "/", clientProperties = mapOf(…)
        }
    }
}
```

## Consume (singleton source)

```kotlin
.rabbitmq().consume {
    name = "consume-battery-state"
    queue("battery_state")
    prefetchCount(10)
    concurrency(1)
}
.deserialize(MessageStringDeserializer::class)
.map { it.record.value }
```

Deserializers live in `io.qalipsis.api.messaging.deserializer`:
`MessageStringDeserializer`, `MessageByteArrayDeserializer`,
`MessageJsonDeserializer(MyType::class)`.

## Produce

```kotlin
.rabbitmq().produce {
    name = "produce-battery-state"
    concurrency(1)
    records { _, input ->
        listOf(RabbitMqProducerRecord(
            exchange = "battery_state",
            routingKey = "battery_state",
            props = null,
            value = objectMapper.writeValueAsBytes(input),
        ))
    }
}
```

## Gotchas

- The queue and the exchange must exist; the plugin does not declare them. Say so in the
  deliverable's prerequisites.
- `prefetchCount` caps unacknowledged messages per consumer — too high and one minion starves
  the others.
- Imports: `io.qalipsis.plugins.rabbitmq.rabbitmq`, `…rabbitmq.consumer.consume`,
  `…rabbitmq.producer.produce`, `…rabbitmq.configuration.defaults`.
