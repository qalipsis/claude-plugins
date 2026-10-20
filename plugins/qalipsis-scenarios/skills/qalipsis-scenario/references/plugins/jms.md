---
plugin: jms
namespace: jms()
coordinate: io.qalipsis.plugin:qalipsis-plugin-jms
gradle: jms()
steps: [consume, produce]
exports: []
---

# JMS plugin (javax.jms)

For brokers with a `javax.jms` client — ActiveMQ 5, older WebSphere MQ. For `jakarta.jms`
(ActiveMQ Artemis, Jakarta EE 9+), use `plugins/jakarta-ee.md`; mixing the two namespaces in
one project breaks at runtime.

## Defaults block

```kotlin
scenario {
    jms().defaults {
        connection { ActiveMQConnectionFactory(brokerUrl).createConnection(jmsUser, jmsPassword) }
        queueConnection { ActiveMQConnectionFactory(brokerUrl).createQueueConnection() }
        // topicConnection { … } for topics
    }
}
```

The connection is a factory lambda, so the broker's own client configures TLS and failover.

## Consume (singleton source)

```kotlin
.jms().consume {
    name = "consume-battery-state"
    queues("battery_state")          // or topics("battery_state")
}
.deserialize(JmsJsonDeserializer(BatteryState::class))
.map { it.record.value }
```

## Produce

```kotlin
.jms().produce {
    name = "produce-battery-state"
    records { _, input ->
        listOf(JmsProducerRecord(
            destination = ActiveMQQueue("battery_state"),
            messageType = JmsMessageType.BYTES,
            value = objectMapper.writeValueAsBytes(input),
        ))
    }
}
```

`JmsMessageType`: `TEXT`, `BYTES`, `OBJECT`, `MAP`, `AUTO`.

## Gotchas

- The broker client jar is not bundled — add `org.apache.activemq:activemq-client` (or the
  vendor's) to the project and mention it.
- Imports: `io.qalipsis.plugins.jms.jms`, `…jms.consumer.consume`, `…jms.producer.produce`,
  `…jms.configuration.defaults`.
