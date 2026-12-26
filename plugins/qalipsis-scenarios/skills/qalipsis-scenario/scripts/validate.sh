#!/usr/bin/env bash
# Verifies generated QALIPSIS scenarios against the pinned QALIPSIS BOM.
#
# YAML and JSON scenarios are first checked without a JVM (scripts/check_scenario.py), then
# loaded by QALIPSIS with --validate, which reports the errors with their file, line and column.
# Kotlin scenarios are compiled.
#
# The point is to never hand the user a scenario that does not load. When the verification cannot
# run at all (no JDK, no network for the dependencies), this script says so explicitly instead
# of staying silent, so the skill can report an unverified scenario as unverified.
#
# Usage:
#   scripts/validate.sh path/to/my-scenario.yaml [more.yaml …]
#   scripts/validate.sh path/to/MyScenario.kt [more.kt …]
#   scripts/validate.sh --keep path/to/my-scenario.yaml     # keep the work directory for debugging
#   scripts/validate.sh --help
#
# Versions come from templates/validation-project/gradle.properties and can be overridden for a
# single run, which is how you check a scenario against another QALIPSIS release:
#   QALIPSIS_VERSION=0.19.b scripts/validate.sh my-scenario.yaml
#   QALIPSIS_GRADLE_PLUGIN_VERSION=0.1.8 KOTEST_VERSION=5.9.1 scripts/validate.sh MyScenario.kt

set -uo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="${SKILL_DIR}/templates/validation-project"
WORK_DIR="${QALIPSIS_VALIDATION_DIR:-${SKILL_DIR}/.validation-work}"
KEEP=0
SOURCES=()

usage() {
    sed -n '2,22p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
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
    echo "No scenario given. Usage: validate.sh <scenario.yaml|scenario.kt> […]" >&2
    exit 2
fi

KOTLIN=()
DECLARATIVE=()
for source in "${SOURCES[@]}"; do
    if [[ ! -f "${source}" ]]; then
        echo "File not found: ${source}" >&2
        exit 2
    fi
    case "${source}" in
        *.kt) KOTLIN+=("${source}") ;;
        *.yaml|*.yml|*.json) DECLARATIVE+=("${source}") ;;
        *) echo "Unsupported file ${source}: expected .yaml, .yml, .json or .kt" >&2; exit 2 ;;
    esac
done
if [[ ${#KOTLIN[@]} -gt 0 && ${#DECLARATIVE[@]} -gt 0 ]]; then
    echo "Verify the Kotlin and the YAML/JSON scenarios in two separate runs." >&2
    exit 2
fi

if [[ ${#DECLARATIVE[@]} -gt 0 ]]; then
    # The check without JVM is fast and precise: fix what it reports before loading QALIPSIS.
    python3 "${SKILL_DIR}/scripts/check_scenario.py" "${DECLARATIVE[@]}"
    CHECK_STATUS=$?
    if [[ ${CHECK_STATUS} -ne 0 && ${CHECK_STATUS} -ne 3 ]]; then
        exit ${CHECK_STATUS}
    fi
fi

if ! command -v java >/dev/null 2>&1; then
    echo "VALIDATION UNAVAILABLE: no 'java' on the PATH. QALIPSIS 0.19 needs a JDK 21 or later." >&2
    echo "Report the scenario as not verified by QALIPSIS rather than as verified." >&2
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
OUTPUT_FILE="$(mktemp)"
FAILED=0

# Runs one Gradle task on the given sources; the messaging API selects the broker clients on the
# classpath, because the javax (JMS) and Jakarta clients share their class names.
run_task() {
    local messaging="$1"
    shift
    local sources=("$@")
    rm -rf "${WORK_DIR}/src" "${WORK_DIR}/validation.properties"
    if [[ ${#DECLARATIVE[@]} -gt 0 ]]; then
        local scenarios_dir="${WORK_DIR}/src/main/resources/scenarios"
        mkdir -p "${scenarios_dir}"
        cp "${sources[@]}" "${scenarios_dir}/"
        # A scenario is only loaded when its required properties and secrets have a value, and the
        # connections resolve their host: placeholders and localhost are used for the verification.
        python3 "${SKILL_DIR}/scripts/check_scenario.py" --validation-properties "${sources[@]}" \
            > "${WORK_DIR}/validation.properties" 2>/dev/null || true
        TASK=qalipsisValidateScenarios
    else
        local source package target_dir
        for source in "${sources[@]}"; do
            # Lay the file out under its package so Kotlin's warnings stay readable.
            package="$(sed -n 's/^package \([a-zA-Z0-9_.]*\).*/\1/p' "${source}" | head -1)"
            target_dir="${WORK_DIR}/src/main/kotlin/${package//.//}"
            mkdir -p "${target_dir}"
            cp "${source}" "${target_dir}/"
        done
        TASK=compileKotlin
    fi
    (cd "${WORK_DIR}" && ./gradlew --console=plain --no-daemon "${GRADLE_PROPERTIES[@]}" \
        "-Pqalipsis.validation.messaging=${messaging}" "${TASK}") >>"${OUTPUT_FILE}" 2>&1
}

if [[ ${#DECLARATIVE[@]} -gt 0 ]]; then
    JMS_FILES=()
    OTHER_FILES=()
    for source in "${DECLARATIVE[@]}"; do
        if grep -qE '"?jms\.(produce|consume)"?[[:space:]]*:' "${source}"; then
            JMS_FILES+=("${source}")
        else
            OTHER_FILES+=("${source}")
        fi
    done
    [[ ${#OTHER_FILES[@]} -gt 0 ]] && { run_task jakarta "${OTHER_FILES[@]}" || FAILED=1; }
    [[ ${#JMS_FILES[@]} -gt 0 ]] && { run_task jms "${JMS_FILES[@]}" || FAILED=1; }
    SUCCESS="VALIDATION OK — QALIPSIS ${QALIPSIS_VERSION} loads the scenario(s) with --validate."
else
    run_task jakarta "${KOTLIN[@]}" || FAILED=1
    SUCCESS="COMPILATION OK — the scenario compiles against QALIPSIS ${QALIPSIS_VERSION}."
fi

if [[ ${FAILED} -eq 0 ]]; then
    echo "${SUCCESS}"
else
    if grep -qiE "could not resolve|connect timed out|unable to resolve|no cached version|offline mode" "${OUTPUT_FILE}"; then
        echo "VALIDATION UNAVAILABLE: dependencies could not be resolved (no network, or QALIPSIS ${QALIPSIS_VERSION} is not published where this project looks)." >&2
        echo "Report the scenario as not verified rather than as verified. Details:" >&2
        grep -iE "could not resolve|connect timed out|unable to resolve|no cached version" "${OUTPUT_FILE}" | head -5 >&2
        [[ ${KEEP} -eq 0 ]] && rm -f "${OUTPUT_FILE}"
        exit 3
    fi
    if [[ ${#DECLARATIVE[@]} -gt 0 ]]; then
        echo "VALIDATION FAILED. Messages of QALIPSIS:" >&2
        # The files are verified from the build directory: report the names the user knows.
        grep -E "ERROR|not valid|\.ya?ml:|\.json:" "${OUTPUT_FILE}" | grep -vE "^\s+at " \
            | sed -e "s#${WORK_DIR}/build/resources/main/scenarios/##g" -e 's/^.* ERROR //' | head -40 >&2
    else
        echo "COMPILATION FAILED. Compiler messages:" >&2
        grep -E "^e: |^w: |error:|Caused by" "${OUTPUT_FILE}" | head -40 >&2
    fi
fi

if [[ ${KEEP} -eq 1 ]]; then
    echo "Work directory kept at ${WORK_DIR}; full log at ${OUTPUT_FILE}"
else
    rm -f "${OUTPUT_FILE}"
fi
exit ${FAILED}
