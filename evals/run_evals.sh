#!/usr/bin/env bash
# Runs the eval suite with the Claude CLI and applies the checks to each output.
#
# This costs real model time and tokens, so it is a human-triggered step: CI runs the unit tests
# and the static checkers, not this script.
#
# Each eval is a multi-turn conversation (evals/drive_eval.py): the skill interviews, a simulated
# user answers, and the run ends when the scenario and qalipsis.yml exist or the turn budget is
# spent. The generated scenario is then compiled and both checkers are applied.
#
# Usage:
#   evals/run_evals.sh                       # every eval
#   evals/run_evals.sh 4 5 17                # only these eval ids
#   EVAL_MODEL=claude-sonnet-5-5 evals/run_evals.sh    # model under test (default claude-opus-5)
#   EVAL_JOBS=3 evals/run_evals.sh           # evals run concurrently (default 3)
#   EVAL_USER_MODEL=...                      # simulated user, fixed so models stay comparable
#   PLUGIN_DIR=... evals/run_evals.sh        # point at another checkout of the plugin
#   EVAL_BUDGET=10                           # cumulative spending cap in USD (default 10), shared by every run
#                                            # that uses the same EVAL_WORK_ROOT; calls past it are refused
#   EVAL_BUDGET_FILE=...                     # use another cumulative ledger (a new credit period)
#   EVAL_BATCH_BUDGET=4                      # optional cap for this invocation only
#
# Output: $EVAL_WORK_ROOT/<timestamp>/eval-<id>-<name>/ with the transcript, the generated files
# and the check reports, plus a summary.json aggregating the pass rate per acceptance criterion.
# The work root defaults to a temporary directory outside the repository: the CLI would otherwise
# read the CLAUDE.md files of the parent directories and bias the model under test.

set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="${PLUGIN_DIR:-${REPO}/plugins/qalipsis-scenarios}"
EVAL_WORK_ROOT="${EVAL_WORK_ROOT:-${TMPDIR:-/tmp}/qalipsis-evals}"
RUN_DIR="${EVAL_WORK_ROOT}/$(date +%Y%m%d-%H%M%S)"
EVALS_FILE="${REPO}/evals/evals.json"
MODEL="${EVAL_MODEL:-claude-opus-5}"
USER_MODEL="${EVAL_USER_MODEL:-claude-haiku-5-5}"
JOBS="${EVAL_JOBS:-3}"
BUDGET_TOTAL_FILE="${EVAL_BUDGET_FILE:-${EVAL_WORK_ROOT}/budget-total.json}"
BUDGET_BATCH_FILE="${RUN_DIR}/budget.json"
BUDGET_ARGS=(--budget "${EVAL_BUDGET:-10}" --budget-file "${BUDGET_TOTAL_FILE}")
[[ -n "${EVAL_BATCH_BUDGET:-}" ]] && BUDGET_ARGS+=(--batch-budget "${EVAL_BATCH_BUDGET}" --batch-file "${BUDGET_BATCH_FILE}")
VALIDATE="${PLUGIN_DIR}/skills/qalipsis-scenario/scripts/validate.sh"

(( BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 4) )) \
    || { echo "bash >= 4.4 is required (macOS: brew install bash)." >&2; exit 3; }
command -v claude >/dev/null 2>&1 || { echo "The 'claude' CLI is required to run the evals." >&2; exit 3; }
command -v python3 >/dev/null 2>&1 || { echo "python3 is required to run the evals." >&2; exit 3; }

IDS=()
if [[ "${1:-}" == "--recheck" ]]; then :
elif [[ $# -gt 0 ]]; then
    IDS=("$@")
else
    while IFS= read -r id; do IDS+=("${id}"); done < <(
        python3 -c "import json;print('\n'.join(str(e['id']) for e in json.load(open('${EVALS_FILE}'))['evals']))")
fi

[[ "${1:-}" == "--recheck" ]] || { mkdir -p "${RUN_DIR}"; echo "Eval run: ${RUN_DIR} (plugin: ${PLUGIN_DIR}, model: ${MODEL}, simulated user: ${USER_MODEL}, jobs: ${JOBS})"; }

# Picks the scenario the assistant produced or edited — YAML, JSON or Kotlin, the declarative formats
# first (a fixture only counts once modified).
find_scenario() {
    local work="$1" candidate
    while IFS= read -r candidate; do
        if [[ "${candidate}" == */tests/fixtures/* ]] \
            && cmp -s "${candidate}" "${REPO}/tests/fixtures/${candidate#*/tests/fixtures/}"; then
            continue
        fi
        echo "${candidate}"; return
    done < <(find "${work}" \( -name '*.yaml' -o -name '*.yml' -o -name '*.json' -o -name '*.kt' \) \
        -not -name 'qalipsis.y*ml' -not -name 'application.y*ml' -not -name 'package.json' \
        -not -name 'drive.json' -not -name 'tool_calls.json' -not -name 'check_*.json' -not -name 'summary.json' -not -name 'budget.json' \
        -not -path '*/.simulated-user/*' -not -path '*/.validation/*' -not -path '*/.claude/*' -not -path '*/streams/*' \
        | awk '{ print (/\.kt$/ ? "1 " : "0 ") $0 }' | sort | cut -d' ' -f2-)
}

# Compiles the produced scenario and applies both checkers; usable on its own on a finished run.
# Reads the per-eval expectations of evals.json into the array named by $3.
eval_args() {
    local -n target="$3"
    target=()
    while IFS= read -r -d '' argument; do target+=("${argument}"); done < <(python3 "${REPO}/evals/eval_args.py" "${EVALS_FILE}" "$1" "$2")
}

check_one() {
    local work="$1" scenario yml uses_tcp="" id output_args transcript_args
    id="$(basename "${work}" | cut -d- -f2)"
    eval_args "${id}" output output_args
    eval_args "${id}" transcript transcript_args
    scenario="$(find_scenario "${work}")"
    yml="$(find "${work}" -name 'qalipsis.yml' -not -path '*/.validation/*' | head -1)"
    if [[ -n "${scenario}" ]]; then
        python3 "${REPO}/evals/check_output.py" "${scenario}" ${yml:+--yml "${yml}"} "${output_args[@]}" --json \
            >"${work}/check_output.json" 2>&1 || true
        if [[ -z "${RECHECK}" ]]; then
            QALIPSIS_VALIDATION_DIR="${work}/.validation" bash "${VALIDATE}" "${scenario}" \
                >"${work}/validate.log" 2>&1
            echo "$?" >"${work}/validate.status"
        fi
        grep -qE "netty\(\)\.tcp|netty\.tcp" "${scenario}" && uses_tcp="--uses-tcp"
    else
        echo '{"passed": false, "checks": {"scenario-generated": {"passed": false, "detail": "no scenario file produced"}}}' \
            >"${work}/check_output.json"
    fi
    python3 "${REPO}/evals/check_transcript.py" "${work}/transcript.txt" ${uses_tcp} \
        ${scenario:+--scenario "${scenario}"} "${transcript_args[@]}" --json >"${work}/check_transcript.json" 2>&1 || true
}

run_one() {
    local id="$1" name work
    name="$(python3 -c "
import json
print({e['id']: e for e in json.load(open('${EVALS_FILE}'))['evals']}[int('${id}')]['name'])")"
    work="${RUN_DIR}/eval-${id}-${name}"
    mkdir -p "${work}/tests"
    echo "→ eval ${id} (${name})"
    # Fixtures are copied, not linked: an eval that edits one must not touch the repository.
    cp -R "${REPO}/tests/fixtures" "${work}/tests/fixtures"

    QALIPSIS_VALIDATION_DIR="${work}/.validation" python3 "${REPO}/evals/drive_eval.py" \
        --evals "${EVALS_FILE}" --id "${id}" --workdir "${work}" --fixtures "${REPO}/tests/fixtures" \
        --model "${MODEL}" --plugin-dir "${PLUGIN_DIR}" --user-model "${USER_MODEL}" "${BUDGET_ARGS[@]}" \
        >"${work}/drive.out" 2>"${work}/drive.err"
    echo "$?" >"${work}/drive.status"
    check_one "${work}"
    echo "✓ eval ${id} done — spent so far: $(python3 "${REPO}/evals/budget.py" status "${BUDGET_TOTAL_FILE}" 2>&1 || true)"
}

# --recheck RUN_DIR re-applies the checkers to a finished run (after a checker change); nothing is regenerated.
RECHECK=""
if [[ "${1:-}" == "--recheck" ]]; then
    RECHECK="$2"
    RUN_DIR="${RECHECK}"
    for work in "${RUN_DIR}"/eval-*/; do check_one "${work%/}"; done
    python3 "${REPO}/evals/summarize_run.py" "${RUN_DIR}" --model "${MODEL}" --evals "${EVALS_FILE}"
    exit 0
fi

for id in "${IDS[@]}"; do
    while (( $(jobs -rp | wc -l) >= JOBS )); do sleep 2; done
    run_one "${id}" &
done
wait

python3 "${REPO}/evals/summarize_run.py" "${RUN_DIR}" --model "${MODEL}" --evals "${EVALS_FILE}"
