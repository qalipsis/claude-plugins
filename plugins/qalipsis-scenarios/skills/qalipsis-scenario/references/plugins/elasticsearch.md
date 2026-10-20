---
plugin: elasticsearch
namespace: elasticsearch()
coordinate: io.qalipsis.plugin:qalipsis-plugin-elasticsearch
gradle: elasticsearch()
steps: [poll, save, search, mget]
exports: [events, meters]
---

# Elasticsearch plugin

## Defaults block

```kotlin
scenario {
    elasticsearch().defaults {
        client { RestClient.builder(HttpHost.create(elasticsearchUrl)).build() }
    }
}
```

The connection is a `RestClient` factory, so credentials and TLS are configured through the
Elasticsearch client builder itself.

## Poll (singleton source)

```kotlin
elasticsearch().poll {
    name = "poll-battery-state"
    index("battery-state")
    query { """{"query":{"match_all":{}},"sort":["_score"]}""" }
    pollDelay(Duration.ofSeconds(1))
}.flatten()
```

## Save

```kotlin
.elasticsearch().save {
    name = "save-battery-state"
    documents { _, input ->
        listOf(Document(index = "battery-state", id = input.deviceId,
                        source = objectMapper.writeValueAsString(input)))
    }
    keepResponse(true)      // keep the bulk response for assertions
}
```

## Search and mget

```kotlin
.elasticsearch().search {
    name = "search-battery-state"
    index { _, _ -> listOf("battery-state") }
    query { _, input -> """{"query":{"term":{"deviceId":"${input.deviceId}"}}}""" }
    fetchAll()                     // follow the scroll to the end instead of the first page
    mapper { it }                  // optional Jackson mapping of the hits
}
```

`mget` fetches documents by id with the same `client`/`mapper` options and is cheaper than a
search when the ids are known.

## Exporting events and meters to Elasticsearch

```yaml
events:
  export:
    enabled: true
    elasticsearch:
      enabled: true
      urls: http://localhost:9200
      index: qalipsis-events
meters:
  export:
    enabled: true
    elasticsearch:
      enabled: true
      urls: http://localhost:9200
      index: qalipsis-meters
      prefix: qalipsis-
      publishers: 1
      username: elastic
      password: ${ELASTIC_PASSWORD}
```

## Gotchas

- Query strings are raw JSON; build them with `"""…"""` and interpolate only values.
- A poll query needs a deterministic `sort` and a tie breaker field, or records repeat.
- Imports: `io.qalipsis.plugins.elasticsearch.elasticsearch`, `…elasticsearch.poll.poll`,
  `…elasticsearch.save.save`, `…elasticsearch.search.search`, `…elasticsearch.mget.mget`,
  `…elasticsearch.configuration.defaults`.
