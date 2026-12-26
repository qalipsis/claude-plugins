# Validation project

Throwaway Gradle project used by `scripts/validate.sh` to verify generated scenarios against
the QALIPSIS BOM named in `gradle.properties` (`qalipsis.version`):

- the YAML and JSON scenarios are copied to `src/main/resources/scenarios/` and loaded by
  QALIPSIS with `--validate` (task `qalipsisValidateScenarios` of the Gradle plugin), with the
  values that `scripts/check_scenario.py --validation-properties` writes into
  `validation.properties`: placeholders for the required properties and the secrets, and
  `localhost` for the hosts, because `--validate` resolves the host names of the connections;
- the Kotlin scenarios are copied to `src/main/kotlin/` and compiled.

It is not meant to run campaigns — only to answer "does this scenario load?". Every OSS plugin
is on the classpath, so a scenario using any technology is verified without editing the build
file.

Everything it pins is a property of `gradle.properties` — `qalipsis.version`,
`qalipsis.gradle.plugin.version`, `kotest.version`, `jackson.version` — so an upgrade is an edit
there and nothing else. The Gradle plugin version is resolved in `settings.gradle.kts`, because a
`plugins {}` block cannot read a property. A `-SNAPSHOT` version of QALIPSIS is resolved from the
snapshot repository.

```bash
python3 tools/versions.py                            # what is pinned
python3 tools/bump_bom.py 0.19.b --gradle-plugin 0.1.9
QALIPSIS_VERSION=0.19.b scripts/validate.sh my-scenario.yaml   # one run, no edit
```

After an upgrade, regenerate `references/scenario.schema.json` (`tools/refresh_schema.sh`), run
the examples through `scripts/validate.sh` and the eval suite before releasing (see the
repository's `docs/release-strategy.md`).
