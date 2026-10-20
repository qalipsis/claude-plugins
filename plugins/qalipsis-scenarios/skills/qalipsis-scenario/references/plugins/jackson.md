---
plugin: jackson
namespace: jackson()
coordinate: io.qalipsis.plugin:qalipsis-plugin-jackson
gradle: jackson()
steps: [csvToObject, csvToMap, csvToList, jsonToObject, jsonToMap, xmlToObject]
exports: []
---

# Jackson plugin — file-based data sources

Reads a CSV, JSON or XML file and feeds its records into the scenario. This is how a load test
gets realistic input data (user accounts, SKUs, device ids) instead of generated strings.

All steps are singleton sources: declare them at the scenario root and let the distribution
mode decide how minions share the records.

## CSV into a data class

```kotlin
jackson().csvToObject(BatteryState::class) {
    classpath("battery-levels.csv")          // or file("/data/battery-levels.csv")
    header {
        column("deviceId")
        column("timestamp").long()
        column("batteryLevel").integer()
    }
    unicast()                                 // see distribution modes below
}
.configure { name = "next-battery-state" }
.map { record -> record.value }               // a BatteryState; the step emits a DatasourceRecord<BatteryState>
.configure { name = "unwrap-battery-state" }
```

These sources emit one `DatasourceRecord<T>` per record, not a batch, so there is nothing to
`flatten()`: unwrap the row with `record.value` before using its fields (reading a column straight
off the record does not compile). Chained after `.start()`, the unwrapped row feeds the next step,
e.g. `.httpApache().http { request { _, state -> … } }`. This chain is compile-verified against 0.18.f.

## CSV into a map or a list

```kotlin
jackson().csvToMap {
    classpath("battery-levels.csv")
    withHeader()                              // first line holds the column names
    columnSeparator(';')
    quoteChar('"')
    escapeChar('E')
    allowComments()
    header {
        column("1st value").double()
        column("2nd value").string().array(",")
    }
}
```

`csvToList` emits each row as a `List<Any?>` and needs no header declaration.

## JSON and XML

```kotlin
jackson().jsonToObject(BatteryState::class) { classpath("battery-levels.json") }
jackson().jsonToMap { classpath("battery-levels.json") }
jackson().xmlToObject(BatteryState::class) { classpath("battery-levels.xml") }
```

Each accepts `mapper { … }` to configure the Jackson `ObjectMapper` (date formats, unknown
properties).

## Distribution modes

| Mode | Behaviour | Use for |
|---|---|---|
| `unicast()` | each record goes to one minion | accounts, one-shot data |
| `broadcast()` | every minion receives every record | reference data |
| `loop()` | records repeat from the start when exhausted | more minions than rows |

Pick `loop()` when the file is smaller than the minion count — otherwise minions block waiting
for records that never come, which looks like a hanging campaign.

## Gotchas

- `classpath(…)` resolves in `src/main/resources`; `file(…)` takes an absolute or working-dir
  relative path and must exist on every factory.
- Imports: `io.qalipsis.plugins.jackson.jackson`, `…jackson.csv.csvToObject`,
  `…jackson.csv.csvToMap`, `…jackson.csv.csvToList`, `…jackson.json.jsonToObject`,
  `…jackson.json.jsonToMap`, `…jackson.xml.xmlToObject`. There is no `defaults` block: the
  sources are files, not connections.
