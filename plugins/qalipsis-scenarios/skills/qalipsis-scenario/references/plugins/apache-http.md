---
plugin: apache-http
namespace: httpApache()
coordinate: io.qalipsis.plugin:qalipsis-plugin-http
gradle: http()
steps: [http]
exports: []
---

# Apache HTTP plugin

The plugin to use for **every** HTTP step. The Netty HTTP steps still exist but are legacy for
scenario authoring: Apache HTTP owns the connection strategies, HTTP/2, proxies and the
request builders.

## Defaults block

```kotlin
scenario {
    httpApache().defaults {
        connect {
            url(baseUrl)                       // scheme + host + port + context path
            version = HttpVersion.HTTP_1_1     // org.apache.hc.core5.http.HttpVersion
            connectionStrategy {
                strategyType = ConnectionStrategyType.WARMUP
                shared = false
            }
        }
        monitoring { all() }                   // already the default; generate only to turn off
    }
}
```

## Step

```kotlin
.httpApache().http {
    name = "create-order"
    request { stepContext, input ->
        simple(HttpMethod.POST, "/api/orders")
            .addHeader("Authorization", "Bearer $input")
            .body("""{"sku":"A-1"}""", ContentType.APPLICATION_JSON)
    }
}
```

The step's output is `HttpResult<INPUT, String>`:

| Member | Use |
|---|---|
| `response?.code` | status code |
| `response?.body` | body, `String` unless `deserialize(T::class)` was called |
| `response?.headers` | response headers |
| `meters.timeToLastByte`, `timeToFirstByte`, `timeToSuccessfulConnect` | latency assertions |
| `isSuccess` / `isFailure` / `cause` | transport-level outcome |

`.deserialize(OrderResponse::class)` changes the output to
`HttpResult<INPUT, OrderResponse>`, using the JSON or XML deserializer that matches the
response content type.

## Request builders

| Builder | Use | Key calls |
|---|---|---|
| `simple(method, uri)` | normal request | `.body(String, ContentType)`, `.body(ByteArray, contentType)`, `.contentType(…)` |
| `form(method, uri)` | `application/x-www-form-urlencoded` | `.addFormField(name, value)`, `.addFormFields(name, vararg values)` |
| `multipart(method, uri)` | file upload | `.addTextPart`, `.addFilePart`, `.addStreamPart`, `.setBoundary` |

All of them accept `.addHeader(name, value)`, `.addParameter(name, value)`,
`.addCookies(cookie)` and `.withBasicAuth(user, password)`. A relative URI is resolved against
the connection's url, so steps stay readable.

## Connection strategies

| Strategy | Behaviour | When |
|---|---|---|
| `ON_DEMAND` | a connection per request | the plugin default; realistic for clients that do not keep connections |
| `POOL` | pool shared by the minions | mimics an application server; set `maxConnPerRoute` (default 5) and `maxConnTotal` (default 25) |
| `WARMUP` | connections created per minion before the campaign starts | **what generated scenarios use** (`shared = false`), so the first requests are not measuring the TCP+TLS handshake |

`shared = true` lets steps with identical connection settings reuse one client.

## Other connection settings

```kotlin
connect {
    address("api.example.com", 8443)         // host/port without a url
    followRedirections(5)                    // off by default
    inflate()                                // accept compressed responses
    charset(Charsets.ISO_8859_1)
    maxContentLength(5_242_880)
    readTimeout = Duration.ofSeconds(30)
    idleConnectionTimeout = Duration.ofSeconds(60)
    poolConcurrencyPolicy = PoolConcurrencyPolicy.LAX
    tls {
        disableCertificateVerification = true   // test environments only
        disableHostnameVerification = true
        protocols("TLSv1.2", "TLSv1.3")
        ciphers("TLS_AES_256_GCM_SHA384")
    }
    proxy {
        type = HttpProxyType.HTTP            // or SOCKS4, SOCKS5
        address("proxy.local", 3128)
        authenticate("user", "password")
    }
}
```

## Gotchas

- `url()` recomputes scheme, host, port and context path; call it before the other settings that
  depend on them.
- HTTP/2 is `version = HttpVersion.HTTP_2` (Apache constant), not a boolean.
- WebSocket and SSE are not supported in 0.18.f. Drop such requests and tell the user support
  is coming.
- Imports: `io.qalipsis.plugins.http.httpApache`, `…http.http`,
  `…http.configuration.defaults`, `…http.request.HttpMethod`, `…http.ConnectionStrategyType`.
