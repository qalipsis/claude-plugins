---
plugin: jms
namespace: jms()
coordinate: io.qalipsis.plugin:qalipsis-plugin-jms
gradle: jms()
steps: [consume, produce]
declarative: [jms.consume, jms.produce]
exports: []
---

# JMS plugin (javax.jms)

For brokers with a `javax.jms` client — ActiveMQ 5, older WebSphere MQ. For `jakarta.jms`
(ActiveMQ Artemis, Jakarta EE 9+), use `plugins/jakarta-ee.md`; mixing the two namespaces in
one project breaks at runtime.

## Declarative scenario (YAML)

Step types `jms.consume` and `jms.produce`, connection under `scenario.defaults.jms`;
`python3 scripts/check_scenario.py --describe <type>` prints the options of each step.

```yaml
scenario:
  configuration:
    jms.url: { default: "tcp://localhost:61616", description: URL of the broker }
    jms.username: { default: qalipsis, description: User of the broker }
    jms.password: { secret: true, description: Password of the user }
  defaults:
    jms:
      connection:
        provider: activemq                                # activemq, artemis, amqp, ibmmq or sqs
        url: "{{ config('jms.url') }}"
        username: "{{ config('jms.username') }}"
        password: "{{ secret('jms.password') }}"      # only secret() or config(): a literal is refused
```

Produce one message for each item of a list:

```yaml
load:
  - returns:
      name: build-orders
      value: { customer: "customer-{{ context.minionId }}", items: [ 1, 2, 3 ] }
  - jms.produce:
      name: produce-orders
      forEach: input.items
      as: item
      record:
        queue: orders                                    # or topic: orders
        value: { customer: "{{ input.customer }}", item: "{{ item }}" }   # a non-text value is sent as JSON
  - verify:
      name: orders-produced
      that: input.metrics.producedRecords == 3
```

Consume the messages (the consumer starts a chain, each message goes to one minion):

```yaml
load:
  - jms.consume:
      name: consume-orders
      queues: [ orders ]                                 # or topics: [ orders ]
      deserialize: json                                  # string (default), bytes, json or jsonNode
  - verify:
      name: order-consumed
      that:
        - input.record.value.customer.startsWith('customer-')
        - input.meters.consumedBytes > 0
```

- `consume` gives `input.record` (`value` deserialized, `destination`, `offset`, `messageId`,
  `correlationId`, `priority`, `timestamp`…, times in epoch milliseconds) and
  `input.meters.consumedBytes`. Its distribution (`singleton`) is not available in YAML yet.
- `produce` gives `input.input` and `input.metrics` (not `meters`): `recordsToProduce`,
  `producedRecords`, `producedBytes` (TEXT and BYTES only). Each record has `queue` or
  `topic`, `value` and optionally `type` (`TEXT`, `BYTES`, `OBJECT`).
- The client library of the provider is not bundled: add `org.apache.activemq:activemq-client` (or `artemis-jms-client`, `qpid-jms-client`,
  `com.ibm.mq.allclient`, `amazon-sqs-java-messaging-lib`) to the project dependencies.
  A connection property its provider does not use (e.g. `url` for `ibmmq`) makes the scenario fail to load.
- For `sqs`, `username`/`password` are the AWS access key ID and secret access key; `region` and
  `endpoint` (e.g. LocalStack) complete the connection.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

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
