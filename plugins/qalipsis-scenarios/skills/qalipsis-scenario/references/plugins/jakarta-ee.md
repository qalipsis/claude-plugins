---
plugin: jakarta-ee-messaging
namespace: jakarta()
coordinate: io.qalipsis.plugin:qalipsis-plugin-jakarta-ee-messaging
gradle: jakartaMessaging()
steps: [consume, produce]
exports: []
---

# Jakarta EE messaging plugin (jakarta.jms)

Same shape as the JMS plugin, for brokers with a `jakarta.jms` client (ActiveMQ Artemis,
Jakarta EE 9+). Sessions are explicit here, which is what lets a scenario control
acknowledgement.

## Defaults block

```kotlin
scenario {
    jakarta().defaults {
        connection { ActiveMQConnectionFactory(brokerUrl).createConnection(jmsUser, jmsPassword) }
        queueConnection { ActiveMQConnectionFactory(brokerUrl).createQueueConnection() }
        session { connection -> connection.createSession(false, Session.AUTO_ACKNOWLEDGE) }
    }
}
```

## Consume (singleton source)

```kotlin
.jakarta().consume {
    name = "consume-battery-state"
    queues("battery_state")
    session { connection -> connection.createSession(false, Session.AUTO_ACKNOWLEDGE) }
}
.deserialize(JakartaJsonDeserializer(targetClass = BatteryState::class))
.map { it.record.value }
```

## Produce

```kotlin
.jakarta().produce {
    name = "produce-battery-state"
    records { _, input ->
        listOf(JakartaProducerRecord(
            destination = Queue(name = "battery_state"),
            messageType = JakartaMessageType.BYTES,
            value = objectMapper.writeValueAsBytes(input),
        ))
    }
}
```

## Gotchas

- `Session.AUTO_ACKNOWLEDGE` measures throughput; `CLIENT_ACKNOWLEDGE` measures the consumer's
  own pace. Ask which behaviour the test is about.
- Imports: `io.qalipsis.plugins.jakarta.jakarta`, `…jakarta.consumer.consume`,
  `…jakarta.producer.produce`, `…jakarta.configuration.defaults`.
