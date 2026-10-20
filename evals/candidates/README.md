# Candidate descriptions

`description-2026-10-19.txt` is the text applied to `SKILL.md` on 2026-10-19 (commit `eba1233`). Measured on `claude-opus-5`:
baseline (previous text) 30 / 30 positives and 3 / 30 false triggers; candidate 30 / 30 and 0 / 28 (two runs not made).

Two limits to know before trusting or tuning it (details in `evals/reports/2026-10-19-round2-log.md`):

1. **The benefit was only observed inside a QALIPSIS bootstrap project.** The one false trigger it removed (the Gatling query) did
   not occur with the previous text in an empty directory (0 / 3). Its "do not use for other load-testing tools" clause targets that
   context.
2. **Positives have never been measured without a project in the working directory**, with either text, so the broader
   create / extend / debug / fix wording is unmeasured outside a QALIPSIS repository.

If over-triggering is reported outside a QALIPSIS repository, start by comparing with the previous text
(`git show ed8c3de:plugins/qalipsis-scenarios/skills/qalipsis-scenario/SKILL.md`) using
`evals/run_triggers.py --description-file`, without `--seed`.
