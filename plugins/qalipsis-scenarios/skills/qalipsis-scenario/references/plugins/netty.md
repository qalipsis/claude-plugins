---
plugin: netty
namespace: netty()
coordinate: io.qalipsis.plugin:qalipsis-plugin-netty
gradle: netty()
steps: [tcp, tcpWith, closeTcp, udp, mqttPublish, mqttSubscribe, http, httpWith, closeHttp]
exports: []
---

# Netty plugin — TCP, UDP, MQTT

Use Netty for raw TCP, UDP and MQTT. For HTTP, use the Apache HTTP plugin instead
(`plugins/apache-http.md`); `netty().http` remains for scenarios that already use it.

## Defaults block

```kotlin
scenario {
    netty().defaults {
        tcpConnection { address(tcpHost, tcpPort); noDelay = true; keepConnectionAlive = true }
        udpConnection { address(udpHost, udpPort) }
        mqttConnection { host = mqttHost; port = mqttPort }
    }
}
```

## TCP

```kotlin
.netty().tcp {
    name = "send-frame"
    connect {
        address(tcpHost, tcpPort)
        noDelay = true
        keepConnectionAlive = true
        // pool { size = 50 }            // pool shared by the minions
        // tls { disableCertificateVerification = true }
    }
    request { stepContext, input -> input.toByteArray(StandardCharsets.UTF_8) }
}
```

Output carries the response `ByteArray` and the same meters as HTTP
(`timeToSuccessfulConnect`, `timeToLastByte`, …).

### Connection reuse — always ask

A TCP step opens its own connection unless it explicitly reuses an earlier one. Ask for each
TCP step, because the answer changes what the test measures: reuse measures the protocol,
reconnecting measures the handshake too.

```kotlin
.netty().tcp { name = "login-frame"; connect { address(host, port); keepConnectionAlive = true }
               request { _, _ -> loginFrame() } }
.netty().tcpWith("login-frame") {
    name = "query-frame"
    request { _, _ -> queryFrame() }
    iterate(100)
}
.closeTcp("login-frame")      // after the last step that uses the connection
```

`tcpWith` takes no `connect` block — that is the point. `closeTcp` releases the connection;
without it the connection lives until the minion ends.

## UDP

```kotlin
.netty().udp {
    name = "send-datagram"
    iterations = 5
    connect { address(udpHost, udpPort); connectTimeout = Duration.ofSeconds(2) }
    request { context, input -> input.toByteArray(StandardCharsets.UTF_8) }
}
```

## MQTT

```kotlin
.netty().mqttPublish {
    name = "publish-reading"
    connect { host = mqttHost; port = mqttPort }
    protocol(MqttVersion.MQTT_3_1_1)
    clientName("qalipsis-publisher")
    auth { username = mqttUser; password = mqttPassword }
    records { context, input ->
        listOf(MqttPublishRecord(
            value = input.toString(),
            topicName = "devices/sensors/temperature",
            qoS = MqttQoS.EXACTLY_ONCE,
            retainedMessage = false,
        ))
    }
}
```

`mqttSubscribe` is a singleton source step: `topicFilter("devices/#")`, `qoS(…)`,
`concurrency(n)`, `clientName(…)`. Use it on a side branch and join its records with
`innerJoin` when verifying what the system under test published.

## Gotchas

- `address(host, port)` resolves the host at configuration time.
- MQTT QoS `EXACTLY_ONCE` costs round trips; mention it when the user asks why throughput is low.
- Imports: `io.qalipsis.plugins.netty.netty`, `…netty.tcp.spec.tcp`, `…netty.tcp.spec.tcpWith`,
  `…netty.tcp.spec.closeTcp`, `…netty.udp.spec.udp`, `…netty.mqtt.publisher.spec.mqttPublish`,
  `…netty.mqtt.subscriber.spec.mqttSubscribe`, `…netty.configuration.defaults`.
- MQTT types used by `mqttPublish` (compile-verified against 0.18.f; note that `MqttQoS` is the plugin's own enum, not Netty's):
  `io.qalipsis.plugins.netty.mqtt.publisher.MqttPublishRecord`, `io.qalipsis.plugins.netty.mqtt.spec.MqttQoS`,
  `io.qalipsis.plugins.netty.mqtt.spec.MqttVersion`.
