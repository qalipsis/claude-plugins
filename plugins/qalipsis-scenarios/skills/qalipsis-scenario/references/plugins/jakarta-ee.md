---
plugin: jakarta-ee-messaging
namespace: jakarta()
coordinate: io.qalipsis.plugin:qalipsis-plugin-jakarta-ee-messaging
gradle: jakartaMessaging()
steps: [consume, produce]
declarative: [jakarta.consume, jakarta.produce]
exports: []
---

# Jakarta EE messaging plugin (jakarta.jms)

Same shape as the JMS plugin, for brokers with a `jakarta.jms` client (ActiveMQ Artemis,
Jakarta EE 9+). Sessions are explicit here, which is what lets a scenario control
acknowledgement.

## Declarative scenario (YAML)

Step types `jakarta.consume` and `jakarta.produce`, connection under `scenario.defaults.jakarta`;
`python3 scripts/check_scenario.py --describe <type>` prints the options of each step.

```yaml
scenario:
  configuration:
    jakarta.url: { default: "tcp://localhost:61616", description: URL of the broker }
    jakarta.username: { default: qalipsis, description: User of the broker }
    jakarta.password: { secret: true, description: Password of the user }
  defaults:
    jakarta:
      connection:
        provider: artemis                                 # activemq, artemis, amqp, ibmmq or sqs
        url: "{{ config('jakarta.url') }}"
        username: "{{ config('jakarta.username') }}"
        password: "{{ secret('jakarta.password') }}"      # only secret() or config(): a literal is refused
```

Produce one message for each item of a list:

```yaml
load:
  - returns:
      name: build-orders
      value: { customer: "customer-{{ context.minionId }}", items: [ 1, 2, 3 ] }
  - jakarta.produce:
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
  - jakarta.consume:
      name: consume-orders
      queues: [ orders ]                                 # or topics: [ orders ]
      deserialize: json                                  # string (default), bytes, json, jsonNode or a JakartaDeserializer class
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
- The client library of the provider is not bundled: add `org.apache.activemq:artemis-jakarta-client` (or `activemq-client-jakarta`,
  `qpid-jms-client`, `com.ibm.mq.jakarta.client`, `amazon-sqs-java-messaging-lib`) to the project dependencies.
  A connection property its provider does not use (e.g. `url` for `ibmmq`) makes the scenario fail to load.
- `clientId` applies to the producers only: a `consume` step refuses it, so keep it out of the defaults
  shared with consumers. `sqs` uses `region`, `endpoint`, `accessKeyId` and `secretAccessKey`
  (a secret), not `username`/`password`. `session` sets `transacted` and `acknowledgeMode`.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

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
