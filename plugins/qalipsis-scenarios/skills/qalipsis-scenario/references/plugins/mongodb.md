---
plugin: mongodb
namespace: mongodb()
coordinate: io.qalipsis.plugin:qalipsis-plugin-mongodb
gradle: mongoDb()
steps: [poll, save, search]
declarative: [mongodb.poll, mongodb.save, mongodb.search]
exports: []
---

# MongoDB plugin

## Declarative scenario (YAML)

Steps `mongodb.poll` (singleton source, starts a chain), `mongodb.save` and `mongodb.search`, defaults under
`scenario.defaults.mongodb`; `python3 scripts/check_scenario.py --describe <type>` prints the options of each step.

```yaml
scenario:
  configuration:
    mongodb.url: { default: "mongodb://localhost:27017", description: Connection string of MongoDB without credentials }
    mongodb.username: { default: qalipsis, description: User of MongoDB }
    mongodb.password: { secret: true }
  defaults:
    mongodb:
      connect:
        connectionString: "{{ config('mongodb.url') }}"
        username: "{{ config('mongodb.username') }}"
        password: "{{ secret('mongodb.password') }}"
        authenticationDatabase: admin
```

```yaml
load:
  - returns: { value: { deviceId: "car-1", batteryLevel: 87, timestamp: "2026-10-20T12:34:21Z" } }
  - mongodb.save:
      name: save-battery-state
      database: iot
      collection: batteryState
      records:
        - document: "{{ input }}"        # or forEach: input.items / as: item / record: { document: ... }
  - verify: input.meters.failedRecords == 0
  - mongodb.search:
      name: search-battery-state
      database: iot
      collection: batteryState
      query: { deviceId: "{{ input.input.deviceId }}" }
      sort: { timestamp: DESC }
  - verify:
      - input.documents.size() > 0
      - input.documents[0].batteryLevel >= 0
```

```yaml
  - mongodb.poll:
      name: poll-battery-state
      database: iot
      collection: batteryState
      query: { company: ACME }
      sort: { timestamp: ASC }           # required; its first field is the tie-breaker
      pollDelay: 1s
      flatten: true
  - verify: input.value.batteryLevel >= 0 && input.source == 'iot.batteryState'
```

- `mongodb.poll` forwards one batch per poll (`input.records`, `input.meters.fetchedRecords`); with
  `flatten: true`, one record at a time: the document under `input.value`, plus `id`, `source`, `offset`.
- `mongodb.save` forwards `input.input` and `input.meters` (`savedRecords`, `failedRecords`, `timeToResult`);
  `mongodb.search` adds `input.documents`, each a map of the fields by name.
- A `connect` on a step replaces the one of the defaults as a whole, not option by option.
- Dates saved from texts stay texts: convert them with `"{{ toInstant(...) }}"` to store BSON dates.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

## Defaults block

```kotlin
scenario {
    mongodb().defaults {
        connect { MongoClients.create(mongoUri) }    // mongodb://user:password@host:27017
    }
}
```

The connection is a `MongoClient` factory, so the URI carries credentials, replica set and TLS
options. Keep the URI in a property, never inline.

## Poll (singleton source)

```kotlin
mongodb().poll {
    name = "poll-battery-state"
    search {
        database = "iot"
        collection = "battery_state"
        query = Document()
        sort = linkedMapOf("deviceId" to Sorting.ASC)
        tieBreaker = "deviceId"
    }
    pollDelay(Duration.ofSeconds(1))
}.flatten()
```

## Save

```kotlin
.mongodb().save {
    name = "save-battery-state"
    query {
        database { _, _ -> "iot" }
        collection { _, _ -> "battery_state" }
        documents { _, input -> listOf(Document.parse(objectMapper.writeValueAsString(input))) }
    }
}
```

## Search

```kotlin
.mongodb().search {
    name = "search-battery-state"
    search {
        database { _, _ -> "iot" }
        collection { _, _ -> "battery_state" }
        query { _, input -> Document(mapOf("deviceId" to input.deviceId)) }
        sort { _, _ -> linkedMapOf("timestamp" to Sorting.DESC) }
    }
}
```

## Gotchas

- `poll` needs both a `sort` and a `tieBreaker` on the same field to advance.
- Queries are `org.bson.Document`; `Document.parse("""{…}""")` accepts raw JSON when that reads
  better.
- Imports: `io.qalipsis.plugins.mongodb.mongodb`, `…mongodb.poll.poll`, `…mongodb.save.save`,
  `…mongodb.search.search`, `…mongodb.configuration.defaults`, `…mongodb.Sorting`.
