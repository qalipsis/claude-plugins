# Compatibility

The plugin follows QALIPSIS: each release targets exactly one QALIPSIS BOM, and the scenarios it
generates are compiled against that BOM before release.

| Plugin | QALIPSIS BOM | Status | Supported until |
|---|---|---|---|
| 1.x | 0.18.f | current | next QALIPSIS minor + 6 months |

Two QALIPSIS lines are supported at a time: the current one and the previous one. Users pinned to
an older QALIPSIS install the plugin version whose `+bom` suffix matches their line.

## Version scheme

`MAJOR.MINOR.PATCH+bom<QALIPSIS BOM>` — for example `1.0.0+bom0.18.f`. The build metadata is the
version field of both `plugin.json` and the marketplace entry; `claude plugin validate` accepts
it, so no custom field is needed. If marketplace tooling ever strips it, fall back to a plain
`1.0.0` plus a `qalipsisBom` field in `plugin.json` — Claude Code ignores unknown fields at load
time and only warns about them.

| Change | Bump |
|---|---|
| New QALIPSIS BOM | MINOR (MAJOR if the conversation flow breaks) |
| New phase or mandatory rule in SKILL.md | MINOR |
| Reference fix, example tweak, description tuning | PATCH |
| Breaking change to the step-graph JSON schema | MAJOR |

## What is pinned, and where

Everything a compilation depends on is a property of the validation project
(`plugins/qalipsis-scenarios/skills/qalipsis-scenario/templates/validation-project/gradle.properties`):

| Property | What it pins |
|---|---|
| `qalipsis.version` | the QALIPSIS BOM the generated scenarios compile against |
| `qalipsis.gradle.plugin.version` | `io.qalipsis.bootstrap`, resolved in `settings.gradle.kts` because a `plugins {}` block cannot read a property |
| `kotest.version` | Kotest — a main-source dependency here, since `verify {}` is main-source code |
| `jackson.version` | Jackson, for the examples that serialize payloads |

`python3 tools/versions.py` prints them. The BOM additionally appears in the `plugin.json`
version metadata, the matching marketplace entry, this file, the README and the skill's statement
of its target.

Bump them with the tool, which keeps every copy in step:

```bash
python3 tools/bump_bom.py 0.18.g                     # BOM everywhere, prose included
python3 tools/bump_bom.py --gradle-plugin 0.1.7      # Gradle plugin only
python3 tools/bump_bom.py 0.18.g --gradle-plugin 0.1.7 --kotest 5.9.1
```

`tools/lint_plugin.py` fails the build when a version is hard-coded in a build file, when one of
the four properties is missing, or when the manifest metadata and `qalipsis.version` drift apart.

To try another release without changing anything, override per run:

```bash
QALIPSIS_VERSION=0.18.g scripts/validate.sh MyScenario.kt
QALIPSIS_GRADLE_PLUGIN_VERSION=0.1.7 scripts/validate.sh MyScenario.kt
```
