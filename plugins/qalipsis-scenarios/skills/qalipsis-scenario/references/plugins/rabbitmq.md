---
plugin: rabbitmq
namespace: rabbitmq()
coordinate: io.qalipsis.plugin:qalipsis-plugin-rabbitmq
gradle: rabbitMq()
steps: [consume, produce]
declarative: [rabbitmq.consume, rabbitmq.produce]
exports: []
---

# RabbitMQ plugin

## Declarative scenario (YAML)

Steps `rabbitmq.consume` (source, starts a chain) and `rabbitmq.produce`, defaults under
`scenario.defaults.rabbitmq`; `python3 scripts/check_scenario.py --describe <type>` prints the options of each step.

```yaml
scenario:
  configuration:
    rabbitmq.host: { default: localhost, description: Host of the RabbitMQ broker }
    rabbitmq.port: { type: integer, default: 5672, description: AMQP port of the broker }
    rabbitmq.username: { default: qalipsis, description: User of the broker }
    rabbitmq.password: { secret: true }
    rabbitmq.virtual-host: { default: /, description: Virtual host }
  defaults:
    rabbitmq:
      connection:
        host: "{{ config('rabbitmq.host') }}"
        port: "{{ config('rabbitmq.port') }}"
        username: "{{ config('rabbitmq.username') }}"
        password: "{{ secret('rabbitmq.password') }}"
        virtualHost: "{{ config('rabbitmq.virtual-host') }}"
```

```yaml
load:
  - rabbitmq.consume:
      name: consume-battery-state
      queue: battery_state
      prefetchCount: 10
      concurrency: 2
      deserialize: json                  # string (default), bytes, json or jsonNode
  - verify: input.routingKey == 'battery_state' && input.value.batteryLevel >= 0
  - rabbitmq.produce:
      name: publish-processed-state
      records:                           # or forEach: input.items / as: item / record: {...}
        - exchange: processed
          routingKey: "{{ input.value.deviceId }}"
          value: "{{ input.value }}"
          properties: { contentType: application/json }
  - verify: size(input.records) == 1 && input.records[0].exchange == 'processed'
```

- `rabbitmq.consume` forwards one message at a time (no `flatten`): the body under `input.value`, plus
  `exchangeName`, `routingKey`, `offset`, `consumedTimestamp` and the AMQP `properties`.
- `rabbitmq.produce` sends a text in UTF-8, bytes unchanged and any other value as JSON; it forwards
  `input.input` and `input.records` (`exchange`, `routingKey`, `props`, `value` as bytes: compare with `b'...'`).
- A `connection` on a step overrides only the options it sets on top of the defaults.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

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
