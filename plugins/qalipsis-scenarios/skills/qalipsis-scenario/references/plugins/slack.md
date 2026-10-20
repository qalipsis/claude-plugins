---
plugin: slack
namespace: none
coordinate: io.qalipsis.plugin:qalipsis-plugin-slack
gradle: slack()
steps: []
exports: []
publishes: [report]
---

# Slack plugin — report publication only

No scenario steps. The plugin posts the campaign report to a Slack channel when the campaign
ends.

```yaml
report:
  export:
    slack:
      enabled: true
      channel: "#performance"
      token: ${SLACK_BOT_TOKEN}
      status: FAILED              # ALL, FAILED, SUCCESSFUL, WARNING, ABORTED
      url: https://slack.com/api/chat.postMessage
```

`channel` and `token` are required; `url` defaults to Slack's `chat.postMessage` endpoint and
only changes for a proxy or an on-premises gateway. The token is a bot token with
`chat:write` on the channel — a required, defaultless property that belongs in an environment
variable.
