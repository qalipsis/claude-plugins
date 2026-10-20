#!/usr/bin/env bash
# Compiles generated QALIPSIS scenarios against the pinned QALIPSIS BOM.
#
# The point is to never hand the user a scenario that does not compile. When compilation cannot
# run at all (no JDK, no network for the dependencies), this script says so explicitly instead
# of staying silent, so the skill can report an unverified scenario as unverified.
#
# Usage:
#   scripts/validate.sh path/to/MyScenario.kt [more.kt …]
#   scripts/validate.sh --keep path/to/MyScenario.kt     # keep the work directory for debugging
#   scripts/validate.sh --help
#
# Versions come from templates/validation-project/gradle.properties and can be overridden for a
# single run, which is how you check a scenario against another QALIPSIS release:
#   QALIPSIS_VERSION=0.18.g scripts/validate.sh MyScenario.kt
#   QALIPSIS_GRADLE_PLUGIN_VERSION=0.1.7 KOTEST_VERSION=5.9.1 scripts/validate.sh MyScenario.kt

set -uo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="${SKILL_DIR}/templates/validation-project"
WORK_DIR="${QALIPSIS_VALIDATION_DIR:-${SKILL_DIR}/.validation-work}"
KEEP=0
SOURCES=()

usage() {
    sed -n '2,18p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

for argument in "$@"; do
    case "${argument}" in
        --help|-h) usage; exit 0 ;;
        --keep) KEEP=1 ;;
        -*) echo "Unknown option: ${argument}" >&2; usage >&2; exit 2 ;;
        *) SOURCES+=("${argument}") ;;
    esac
done

if [[ ${#SOURCES[@]} -eq 0 ]]; then
    echo "No Kotlin file given. Usage: validate.sh <scenario.kt> [more.kt …]" >&2
    exit 2
fi

for source in "${SOURCES[@]}"; do
    if [[ ! -f "${source}" ]]; then
        echo "File not found: ${source}" >&2
        exit 2
    fi
done

if ! command -v java >/dev/null 2>&1; then
    echo "VALIDATION UNAVAILABLE: no 'java' on the PATH. QALIPSIS 0.18 needs a JDK 11 or later." >&2
    echo "Report the scenario as not compiled rather than as verified." >&2
    exit 3
fi

# Each pinned version: the environment wins over gradle.properties, which is the single place
# an upgrade edits.
pinned() {
    sed -n "s/^$1=//p" "${TEMPLATE}/gradle.properties" | head -1
}
QALIPSIS_VERSION="${QALIPSIS_VERSION:-$(pinned qalipsis.version)}"
QALIPSIS_GRADLE_PLUGIN_VERSION="${QALIPSIS_GRADLE_PLUGIN_VERSION:-$(pinned qalipsis.gradle.plugin.version)}"
KOTEST_VERSION="${KOTEST_VERSION:-$(pinned kotest.version)}"
JACKSON_VERSION="${JACKSON_VERSION:-$(pinned jackson.version)}"

GRADLE_PROPERTIES=(
    "-Pqalipsis.version=${QALIPSIS_VERSION}"
    "-Pqalipsis.gradle.plugin.version=${QALIPSIS_GRADLE_PLUGIN_VERSION}"
    "-Pkotest.version=${KOTEST_VERSION}"
    "-Pjackson.version=${JACKSON_VERSION}"
)

echo "Validating ${#SOURCES[@]} file(s) against QALIPSIS ${QALIPSIS_VERSION} (Gradle plugin ${QALIPSIS_GRADLE_PLUGIN_VERSION}, Kotest ${KOTEST_VERSION})…"

mkdir -p "${WORK_DIR}"
# Keep the Gradle caches of previous runs; replace only the sources.
for item in build.gradle.kts settings.gradle.kts gradle.properties gradlew gradlew.bat gradle; do
    cp -R "${TEMPLATE}/${item}" "${WORK_DIR}/" 2>/dev/null || true
done
chmod +x "${WORK_DIR}/gradlew" 2>/dev/null || true
rm -rf "${WORK_DIR}/src/main/kotlin"
mkdir -p "${WORK_DIR}/src/main/kotlin"
for source in "${SOURCES[@]}"; do
    # Lay the file out under its package so Kotlin's warnings stay readable.
    package="$(sed -n 's/^package \([a-zA-Z0-9_.]*\).*/\1/p' "${source}" | head -1)"
    target_dir="${WORK_DIR}/src/main/kotlin/${package//.//}"
    mkdir -p "${target_dir}"
    cp "${source}" "${target_dir}/"
done

cd "${WORK_DIR}" || exit 3
OUTPUT_FILE="$(mktemp)"
./gradlew --console=plain --no-daemon "${GRADLE_PROPERTIES[@]}" compileKotlin >"${OUTPUT_FILE}" 2>&1
STATUS=$?

if [[ ${STATUS} -eq 0 ]]; then
    echo "COMPILATION OK — the scenario compiles against QALIPSIS ${QALIPSIS_VERSION}."
else
    if grep -qiE "could not resolve|connect timed out|unable to resolve|no cached version|offline mode" "${OUTPUT_FILE}"; then
        echo "VALIDATION UNAVAILABLE: dependencies could not be resolved (no network, or QALIPSIS ${QALIPSIS_VERSION} is not published where this project looks)." >&2
        echo "Report the scenario as not compiled rather than as verified. Details:" >&2
        grep -iE "could not resolve|connect timed out|unable to resolve|no cached version" "${OUTPUT_FILE}" | head -5 >&2
        [[ ${KEEP} -eq 0 ]] && rm -f "${OUTPUT_FILE}"
        exit 3
    fi
    echo "COMPILATION FAILED. Compiler messages:" >&2
    grep -E "^e: |^w: |error:|Caused by" "${OUTPUT_FILE}" | head -40 >&2
fi

if [[ ${KEEP} -eq 1 ]]; then
    echo "Work directory kept at ${WORK_DIR}; full log at ${OUTPUT_FILE}"
else
    rm -f "${OUTPUT_FILE}"
fi
exit ${STATUS}
