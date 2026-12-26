---
plugin: netty
namespace: netty()
coordinate: io.qalipsis.plugin:qalipsis-plugin-netty
gradle: netty()
steps: [tcp, tcpWith, closeTcp, udp, mqttPublish, mqttSubscribe, http, httpWith, closeHttp]
declarative: [netty.http, netty.httpWith, netty.closeHttp, netty.tcp, netty.tcpWith, netty.closeTcp, netty.udp, netty.mqttPublish, netty.mqttSubscribe]
exports: []
---

# Netty plugin — HTTP, TCP, UDP, MQTT

Netty is the plugin for every HTTP test (HTTP/1.1 and HTTP/2, steps `http`, `httpWith`, `closeHttp`),
as well as for raw TCP, UDP and MQTT (3.1, 3.1.1, 5). There is no other HTTP plugin in QALIPSIS 0.19.

## Declarative scenario (YAML)

Steps `netty.http`, `netty.tcp`, `netty.udp`, `netty.mqttSubscribe` (start a chain), `netty.httpWith`,
`netty.closeHttp`, `netty.tcpWith`, `netty.closeTcp`, `netty.mqttPublish`, defaults under
`scenario.defaults.netty` (`httpConnection`, `tcpConnection`, `udpConnection`, `mqttConnection`);
`python3 scripts/check_scenario.py --describe <type>` prints the options of each step.

```yaml
scenario:
  configuration:
    http.base-url: { default: "https://api.example.com", description: Base URL of the system under test }
    http.username: { default: load-tester, description: User of the login }
    http.password: { secret: true }
    tcp.host: { default: localhost, description: Host of the TCP server }
    tcp.port: { type: integer, default: 9000, description: Port of the TCP server }
  defaults:
    netty:
      httpConnection:
        url: "{{ config('http.base-url') }}"   # its path prefixes the relative URIs
        version: HTTP_1_1                      # or HTTP_2_0
        keepConnectionAlive: true
      tcpConnection: { host: "{{ config('tcp.host') }}", port: "{{ config('tcp.port') }}", keepConnectionAlive: true }
```

HTTP: the first request to a server is `netty.http` (with a `name`); every later request to the same server is
`netty.httpWith` with `step: <that name>`, reusing its connection; the chain ends with `netty.closeHttp`.

```yaml
load:
  - netty.http:
      name: login
      request:                           # or the short form `request: /path` for a GET
        method: POST
        uri: /auth/login
        body: { username: "{{ config('http.username') }}", password: "{{ secret('http.password') }}" }  # an object is sent in JSON
      deserialize: json                  # string (default), json or bytes
  - verify:
      - input.response.statusCode == 200
      - input.response.body.token != ''
      - input.meters.timeToLastByte < duration('1s')
  - netty.httpWith:
      name: get-profile
      step: login
      request: { method: GET, uri: /me, headers: { Authorization: "Bearer {{ input.response.body.token }}" } }
      deserialize: json
  - verify: input.response.statusCode == 200 && input.response.body.id != ''
  - netty.httpWith:
      name: list-orders
      step: login
      request:
        method: GET
        uri: "/users/{{ input.response.body.id }}/orders"
        headers: { Authorization: "Bearer {{ input.input.response.body.token }}" }   # login, two HTTP steps back
  - verify: input.response.statusCode == 200
  - netty.closeHttp: { name: close-login, step: login }
```

TCP follows the same pattern, the request being `text`, `base64` or `hex`:

```yaml
  - netty.tcp:
      name: login-frame
      connect: { host: "{{ config('tcp.host') }}", port: "{{ config('tcp.port') }}", noDelay: true, keepConnectionAlive: true }
      request: { text: "LOGIN {{ context.minionId }}" }
  - verify: input.meters.timeToSuccessfulConnect < duration('1s')
  - netty.tcpWith: { name: query-frame, step: login-frame, request: { hex: 4d79207365636f6e64 }, iterate: { times: 100 } }
  - netty.closeTcp: { name: close-login-frame, step: login-frame }
```

- An HTTP step forwards `input.input` (its own input), `input.response` (`statusCode`, `status`, `headers`,
  `cookies`, `contentType`, `body`, `bodyBytes`) and `input.meters` (`timeToSuccessfulConnect`, `timeToFirstByte`,
  `timeToLastByte`, durations compared with `duration('1s')`). Without `deserialize: json` the body is a text.
- Each HTTP/TCP step nests the previous result under `input`: one level per HTTP step. `verify` forwards its
  input unchanged and adds no level; `netty.closeHttp` / `netty.closeTcp` too.
- `request` options: `kind` (`simple` default, `form` with `fields`, `multipart`), `method`, `uri`, `headers`,
  `parameters`, `body`. `httpWith` cannot change the connection (URL, version, TLS, proxy) of its `http` step.
- A failed request (connection refused, timeout) fails the step: the minion goes no further.
- Connections: one per minion by default; `connect.pool: { size: 50 }` shares a pool among the minions,
  `connect.connectionStrategy: { strategyType: WARMUP }` opens them all before the load.
- TCP responses are bytes under `input.response`; `netty.udp` takes `connect` and `request` like `netty.tcp`.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

## Defaults block

```kotlin
scenario {
    netty().defaults {
        httpConnection { url(baseUrl); version = HttpVersion.HTTP_1_1; keepConnectionAlive = true }
        tcpConnection { address(tcpHost, tcpPort); noDelay = true; keepConnectionAlive = true }
        udpConnection { address(udpHost, udpPort) }
        mqttConnection { host = mqttHost; port = mqttPort }
    }
}
```

## HTTP

```kotlin
.netty().http {
    name = "login"
    connect {                                     // omit when the defaults declare httpConnection
        url("https://api.acme.com")
        version = HttpVersion.HTTP_1_1
        keepConnectionAlive = true
    }
    request { context, input ->                   // simple, form or multipart
        simple(HttpMethod.POST, "/auth/login")
            .addHeader("X-Minion", context.minionId)
            .body("{\"username\":\"$user\"}", HttpHeaderValues.APPLICATION_JSON)
    }
}
.deserialize(LoginResponse::class)
.verify { result -> assertThat(result.response?.statusCode).isEqualTo(200) }
.netty().httpWith("login") {                      // reuses the connection of the step "login"
    name = "get-profile"
    request { _, input -> simple(HttpMethod.GET, "/me") }
}
.netty().closeHttp("login")
```

The result exposes `response` (`statusCode`, `body`, …) and `meters` (`timeToLastByte`, …), like in YAML.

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
- Imports: `io.qalipsis.plugins.netty.netty`, `…netty.http.spec.http`, `…netty.http.spec.httpWith`,
  `…netty.http.spec.closeHttp`, `…netty.tcp.spec.tcp`, `…netty.tcp.spec.tcpWith`,
  `…netty.tcp.spec.closeTcp`, `…netty.udp.spec.udp`, `…netty.mqtt.publisher.spec.mqttPublish`,
  `…netty.mqtt.subscriber.spec.mqttSubscribe`, `…netty.configuration.defaults`.
- MQTT types used by `mqttPublish` (compile-verified against 0.18.f; note that `MqttQoS` is the plugin's own enum, not Netty's):
  `io.qalipsis.plugins.netty.mqtt.publisher.MqttPublishRecord`, `io.qalipsis.plugins.netty.mqtt.spec.MqttQoS`,
  `io.qalipsis.plugins.netty.mqtt.spec.MqttVersion`.
