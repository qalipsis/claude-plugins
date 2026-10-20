# Authentication in generated scenarios

QALIPSIS has no dedicated auth step. Authentication is expressed with ordinary HTTP steps,
which keeps the token lifecycle visible in the scenario and the credentials in properties.

## Basic auth

```kotlin
request { _, _ ->
    simple(HttpMethod.GET, "/api/orders").withBasicAuth(apiUser, apiPassword)
}
```

`withBasicAuth` encodes the header itself. `apiUser`/`apiPassword` are `@Property` parameters;
the password has no default.

## API key or bearer token known up front

```kotlin
request { _, _ ->
    simple(HttpMethod.GET, "/api/orders").addHeader("X-Api-Key", apiKey)
}
```

## OAuth2 — client credentials

A form request fetches the token, a `map` extracts it, and the following steps inject it. The
token step runs per minion; if the user wants a single token shared by every minion, declare it
on a non-injected branch and `shelve`/`unshelve` the value instead.

```kotlin
.start()
.returns { Unit }
.httpApache().http {
    name = "fetch-token"
    connect { url(authServerUrl) }                  // only if the auth server differs from the API
    request { _, _ ->
        form(HttpMethod.POST, "/oauth/token")
            .addFormField("grant_type", "client_credentials")
            .addFormField("client_id", oauthClientId)
            .addFormField("client_secret", oauthClientSecret)
            .addFormField("scope", oauthScope)
    }
}
.verify { result -> result.response?.code shouldBe 200 }
.configure { name = "verify-token-request" }
.map { result ->
    objectMapper.readTree(result.response?.body).get("access_token").asText()
}
.configure { name = "extract-access-token" }
.httpApache().http {
    name = "list-orders"
    request { _, token ->
        simple(HttpMethod.GET, "/api/orders").addHeader("Authorization", "Bearer $token")
    }
}
```

## OAuth2 — password and refresh token grants

Same shape, different form fields:

| Grant | Fields |
|---|---|
| `password` | `grant_type=password`, `username`, `password`, `client_id`, `client_secret`, `scope` |
| `refresh_token` | `grant_type=refresh_token`, `refresh_token`, `client_id`, `client_secret` |

A refresh flow that must run only when the token expires belongs in a side branch with
`pace`/`delay`, not in the load-injected branch — re-fetching a token on every iteration
measures the auth server instead of the system under test. Say so when the user asks for it.

## Properties and secrets

```kotlin
@Property(name = "oauth.client-id") clientId: String,              // required
@Property(name = "oauth.client-secret") clientSecret: String,      // required, secret
@Property(name = "oauth.scope", orElse = "inventory.read") scope: String,
```

Secrets get no `orElse`, so a missing value fails at startup. In `qalipsis.yml`, reference the
environment variable instead of the value:

```yaml
oauth:
  client-id: load-test
  client-secret: ${OAUTH_CLIENT_SECRET}
```

Never write a real credential into either file — the scenario is committed to the user's
repository.

## Tokens from the response body

The HTTP step returns the body as `String` by default. Either parse it with Jackson as above, or
let the step deserialize it:

```kotlin
.httpApache().http { … }.deserialize(TokenResponse::class)
```

`deserialize` picks the deserializer from the response content type (JSON and XML out of the
box), and the step's output becomes `HttpResult<INPUT, TokenResponse>`.
