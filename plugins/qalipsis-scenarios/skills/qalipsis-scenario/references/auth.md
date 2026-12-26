# Authentication in generated scenarios

QALIPSIS has no dedicated auth step. Authentication is expressed with ordinary HTTP steps,
which keeps the token lifecycle visible in the scenario and the credentials in the configuration.
The examples are YAML; in Kotlin, the same requests use `withBasicAuth`, `addHeader` and a form
request (see `references/kotlin.md`).

## Basic auth

```yaml
headers:
  authorization: "Basic {{ base64(config('http.username') + ':' + secret('http.password')) }}"
```

`http.username` is a property with a default, `http.password` a secret.

## API key or bearer token known up front

```yaml
headers:
  x-api-key: "{{ secret('orders.api-key') }}"
  authorization: "Bearer {{ secret('orders.bearer-token') }}"
```

## OAuth2 — client credentials

A form request to the authorization server fetches the token, with its own connection, and the
following requests read it from the response. The token step runs once per minion journey; if
the user wants a single token shared by every minion, fetch it in `background` and `shelve` it
instead.

```yaml
load:
  - netty.http:
      name: fetch-token
      connect: { url: "{{ config('oauth.token-url') }}", keepConnectionAlive: true }
      request:
        kind: form
        method: POST
        uri: /oauth/token
        fields:
          grant_type: client_credentials
          client_id: "{{ config('oauth.client-id') }}"
          client_secret: "{{ secret('oauth.client-secret') }}"
          scope: "{{ config('oauth.scope') }}"
      deserialize: json
  - verify: { name: token-granted, that: input.response.statusCode == 200 }
  - netty.http:
      name: create-order
      request:
        method: POST
        uri: /orders
        headers: { authorization: "Bearer {{ input.response.body.access_token }}" }
        body: { sku: A-1, quantity: 2 }
  - verify: { name: order-created, that: input.response.statusCode == 201 }
  - netty.closeHttp: { name: close-fetch-token, step: fetch-token }
  - netty.closeHttp: { name: close-create-order, step: create-order }
```

A later request reads the token through one more `.input` per HTTP step in between
(`input.input.response.body.access_token`), or from a `shelve`d value.

Same shape, different form fields:

| Grant | Fields |
|---|---|
| `password` | `grant_type=password`, `username`, `password`, `client_id`, `client_secret`, `scope` |
| `refresh_token` | `grant_type=refresh_token`, `refresh_token`, `client_id`, `client_secret` |

A refresh flow that must run only when the token expires belongs in `background`, not in the
load chain — re-fetching a token on every iteration measures the auth server instead of the
system under test. Say so when the user asks for it.

## Properties and secrets

```yaml
configuration:
  oauth.token-url: { default: "https://auth.example.com", description: Authorization server }
  oauth.client-id: { description: OAuth2 client id }          # required, no default
  oauth.client-secret: { secret: true }                       # required, secret
  oauth.scope: { default: inventory.read }
```

A secret never has a default, so a missing value fails at startup. In `qalipsis.yml`, it is
provided under `qalipsis.secrets` from an environment variable, never as a value:

```yaml
qalipsis:
  secrets:
    oauth.client-secret: ${OAUTH_CLIENT_SECRET}
```

Never write a real credential into either file — the scenario is committed to the user's
repository.

## Tokens from the response body

The HTTP steps return the body as a text by default. Set `deserialize: json` on the step to read
its fields (`input.response.body.access_token`), or parse the text with
`fromJson(input.response.body).access_token`.
