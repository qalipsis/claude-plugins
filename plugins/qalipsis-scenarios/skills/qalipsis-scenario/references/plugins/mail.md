---
plugin: mail
namespace: none
coordinate: io.qalipsis.plugin:qalipsis-plugin-mail
gradle: mail()
steps: []
declarative: []
exports: []
publishes: [report]
---

# Mail plugin — report publication only

This plugin has no step, in declarative scenarios as in Kotlin: its report publication is configured in qalipsis.yml whatever the format of the scenario.

No scenario steps. The plugin mails the campaign report when the campaign ends, so offer it in
the reporting phase only (and only when the user asks for notifications).

```yaml
report:
  export:
    mail:
      enabled: true
      status: ALL                 # ALL, FAILED, SUCCESSFUL, WARNING, ABORTED (set, comma separated)
      host: smtp.example.com
      port: 587
      username: qalipsis
      password: ${MAIL_PASSWORD}
      authenticationMode: PLAIN   # PLAIN, LOGIN, CRAM_MD5, DIGEST_MD5, XOAUTH2, NONE
      from: no-reply@qalipsis.io
      to:
        - performance@example.com
      cc:
        - lead@example.com
      html: true
      ssl: false
      starttls: true
```

Defaults: `host: localhost`, `port: 25`, `from: no-reply@qalipsis.io`, `status: ALL`,
`html: false`, `ssl: false`, `starttls: false`. `to` is required.

`status: FAILED` is the setting most users actually want for a nightly campaign — a mail per
successful run gets filtered away and then nobody sees the failures either. Say that when they
choose.
