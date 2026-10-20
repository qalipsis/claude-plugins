# Validation project

Throwaway Gradle project used by `scripts/validate.sh` to compile generated scenarios against
the QALIPSIS BOM named in `gradle.properties` (`qalipsis.version`).

It is not meant to run campaigns — only to answer "does this scenario compile?". Every OSS
plugin is on the classpath, so a scenario using any technology compiles without editing the
build file.

Everything it pins is a property of `gradle.properties` — `qalipsis.version`,
`qalipsis.gradle.plugin.version`, `kotest.version`, `jackson.version` — so an upgrade is an edit
there and nothing else. The Gradle plugin version is resolved in `settings.gradle.kts`, because a
`plugins {}` block cannot read a property.

```bash
python3 tools/versions.py                            # what is pinned
python3 tools/bump_bom.py 0.18.g --gradle-plugin 0.1.7
QALIPSIS_VERSION=0.18.g scripts/validate.sh MyScenario.kt   # one run, no edit
```

After an upgrade, run the examples through `scripts/validate.sh` and the eval suite before
releasing (see the repository's `docs/release-strategy.md`).
