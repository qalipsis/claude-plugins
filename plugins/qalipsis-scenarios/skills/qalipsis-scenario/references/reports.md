# Campaign report publication (0.18.f)

Reports describe the campaign as a whole: steps executed, successes, failures, published
meters. They are independent from events/meters export, which feeds dashboards.

| Publisher | Keys | Default | Notes |
|---|---|---|---|
| Live console | `report.export.console-live.enabled` | **on** (standalone) | Interactive, refreshed while the campaign runs. Breaks in headless CI — disable it there. |
| Plain text console | `report.export.console.enabled`, `report.export.console.folder` | off | Final summary in the console; with a folder, one `.txt` per campaign. |
| ASCII file | `report.export.ascii.enabled`, `report.export.ascii.folder` (default `./results`) | off | File-only variant of the text report. |
| HTML | `report.export.html.enabled`, `report.export.html.folder` | off | Structured, interactive, one file per campaign. The GUI serves this one. |
| JUnit | `report.export.junit.enabled`, `report.export.junit.folder` | off | One test case per step, one suite per scenario. For CI integration. |
| Database | `report.export.database.enabled` | off | Persists reports for the GUI and REST API; needs the data storage configured. |
| Mail | `report.export.mail.*` | off | Needs the `mail` plugin. See `plugins/mail.md`. |
| Slack | `report.export.slack.*` | off | Needs the `slack` plugin. See `plugins/slack.md`. |

## Default to offer

Live console **and** HTML: the user watches the run and keeps an artifact afterwards.

```yaml
report:
  export:
    console-live:
      enabled: true
    html:
      enabled: true
      folder: ./build/reports/qalipsis/html
```

When the user does not want the live console, set it to `false` explicitly rather than leaving
it out — it is on by default in standalone mode and a headless CI run fails on it:

```yaml
report:
  export:
    console-live:
      enabled: false
    junit:
      enabled: true
      folder: ./build/test-results/qalipsis
```

## The Gradle plugin already writes some reports

`./gradlew qalipsisRunAllScenarios` (plugin `io.qalipsis.bootstrap`) writes text reports to
`build/reports/qalipsis/text`, HTML to `build/reports/qalipsis/html` and JUnit results to
`build/test-results/qalipsis`. Report keys can also be passed per task:

```kotlin
named<RunQalipsis>("qalipsisRunAllScenarios") {
    configuration(
        "report.export.console-live.enabled" to (System.getenv("CI") != "true").toString(),
        "report.export.junit.enabled" to "true",
    )
}
```

Mention this when the user runs through Gradle: duplicating folders in `qalipsis.yml` then
surprises them with reports in two places.
