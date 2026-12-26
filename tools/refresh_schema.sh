#!/usr/bin/env bash
# Regenerates references/scenario.schema.json, the JSON Schema of the declarative scenarios, from
# the QALIPSIS version pinned in the validation project (or QALIPSIS_VERSION for one run).
#
# The schema is produced by QALIPSIS itself (`--scenario-schema`, through the task
# qalipsisScenarioSchema of the Gradle plugin) with every OSS plugin on the classpath, so it lists
# exactly the steps and options of that version. Run it after every bump of the BOM.
#
# Usage: tools/refresh_schema.sh

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILL="${ROOT}/plugins/qalipsis-scenarios/skills/qalipsis-scenario"
TEMPLATE="${SKILL}/templates/validation-project"
TARGET="${SKILL}/references/scenario.schema.json"
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "${WORK_DIR}"' EXIT

pinned() {
    sed -n "s/^$1=//p" "${TEMPLATE}/gradle.properties" | head -1
}

cp -R "${TEMPLATE}/." "${WORK_DIR}/"
rm -rf "${WORK_DIR}/src" "${WORK_DIR}/build" "${WORK_DIR}/.gradle"
cd "${WORK_DIR}"
./gradlew --console=plain --no-daemon -q \
    "-Pqalipsis.version=${QALIPSIS_VERSION:-$(pinned qalipsis.version)}" \
    "-Pqalipsis.gradle.plugin.version=${QALIPSIS_GRADLE_PLUGIN_VERSION:-$(pinned qalipsis.gradle.plugin.version)}" \
    qalipsisScenarioSchema
cp build/qalipsis/scenario-schema.json "${TARGET}"
echo "Schema written to ${TARGET#"${ROOT}/"}"
