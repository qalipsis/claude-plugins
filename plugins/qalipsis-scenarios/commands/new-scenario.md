---
description: Build a new QALIPSIS load-test scenario (declarative YAML + qalipsis.yml) from your intent, a HAR capture, cURL commands or an OpenAPI specification.
argument-hint: [intent, or a path to a .har / .curl / openapi.yaml file]
---

Build a new QALIPSIS scenario with the `qalipsis-scenario` skill.

Starting point given by the user: $ARGUMENTS

Follow the skill's conversation flow. Before asking anything, work out what the argument already
answers, so the interview starts from what the user said rather than from scratch:

- A path ending in `.har` → parse it with `scripts/har_to_steps.py` and open the conversation
  with the step list and the dropped entries.
- A path ending in `.curl`, `.sh` or `.txt`, or pasted `curl` commands → `scripts/curl_to_steps.py`.
- A path to `openapi.(yaml|yml|json)` or a Swagger file → run `scripts/openapi_to_step.py --list`
  first and ask which operations the journey covers.
- Anything else (a sentence describing the journey, or nothing at all) → start at the intent
  phase: goal, system under test, technical stack, scenario name, load profile.

Then produce the YAML scenario and `qalipsis.yml`, verify the scenario with `scripts/validate.sh`
(the check without JVM, then QALIPSIS `--validate`), and report honestly what was verified and
what still needs the user's input.
