---
plugin: mongodb
namespace: mongodb()
coordinate: io.qalipsis.plugin:qalipsis-plugin-mongodb
gradle: mongoDb()
steps: [poll, save, search]
exports: []
---

# MongoDB plugin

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
