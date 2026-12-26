---
plugin: elasticsearch
namespace: elasticsearch()
coordinate: io.qalipsis.plugin:qalipsis-plugin-elasticsearch
gradle: elasticsearch()
steps: [poll, save, search, mget]
declarative: [elasticsearch.poll, elasticsearch.save, elasticsearch.search, elasticsearch.mget]
exports: [events, meters]
---

# Elasticsearch plugin

## Declarative scenario (YAML)

Step types `elasticsearch.poll`, `elasticsearch.save`, `elasticsearch.search` and
`elasticsearch.mget`, connection under `scenario.defaults.elasticsearch`;
`python3 scripts/check_scenario.py --describe <type>` prints the options of each step.

```yaml
scenario:
  configuration:
    elasticsearch.url: { default: "http://localhost:9200", description: URL of an Elasticsearch node }
    elasticsearch.username: { default: elastic, description: User of the basic authentication }
    elasticsearch.password: { secret: true, description: Password of the user }
  defaults:
    elasticsearch:
      client:
        hosts: [ "{{ config('elasticsearch.url') }}" ]
        username: "{{ config('elasticsearch.username') }}"
        password: "{{ secret('elasticsearch.password') }}"   # or apiKey: "{{ secret('elasticsearch.api-key') }}"
```

Poll the documents written by the tested system (the poll starts a chain):

```yaml
load:
  - elasticsearch.poll:
      name: poll-battery-state
      index: [ battery-state ]
      query: { query: { match_all: {} }, sort: [ timestamp ] }   # the sort clauses are the tie-breaker
      pollDelay: 1s
      flatten: true
  - verify:
      name: battery-level-positive
      that: input.value.batteryLevel > 0
```

Save one document for each item of a list, then search them:

```yaml
load:
  - returns:
      name: build-moves
      value:
        username: "user-{{ context.minionId }}"
        moves: [ { id: 1, action: IN }, { id: 2, action: OUT } ]
  - elasticsearch.save:
      name: save-moves
      forEach: input.moves
      as: move
      record:
        index: building-moves
        id: "{{ input.username }}-{{ move.id }}"
        source: { username: "{{ input.username }}", action: "{{ move.action }}", timestamp: "{{ now() }}" }
  - verify:
      name: moves-saved
      that: input.meters.savedDocuments == 2 && input.meters.failedDocuments == 0
  - delay: { name: wait-index-refresh, duration: 2s }   # documents are searchable after the refresh
  - elasticsearch.search:
      name: search-moves
      index: building-moves
      query: { query: { term: { username: "{{ input.input.username }}" } }, sort: [ timestamp ] }
  - verify:
      name: moves-found
      that:
        - input.second.totalResults == 2
        - input.second.results[0].value.action == 'IN'
```

- `poll` gives a list of documents per poll, or each document with `flatten: true`. A document
  has `index`, `id`, `ordinal`, `receivingInstant` and `value` (the source as a map; the whole
  document with `fullDocument: true`; a Jackson tree with `deserialize: jsonNode`).
- `search` and `mget` give a pair: `input.first` is their input, `input.second` the result with
  `totalResults` and `results`. `fetchAll: true` reads past the result window.
- `save` gives `input.input`, `input.documentsToSave` and `input.meters` (`documentsToSave`,
  `savedDocuments`, `failedDocuments`, `sentBytes`, `timeToResponse`); `keepResponse: true` adds
  `input.responseBody.httpStatus`. A failed bulk request fails the minion.
- `mget` takes `records`, or `forEach`/`record`, each with `index`, `id` and optionally `sourceInclude`.

The sections below describe the Kotlin DSL, used only when the scenario has to be written in Kotlin (see references/kotlin.md).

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
