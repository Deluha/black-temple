# Project Black Temple — operating contract

Assurance of AI agent setups — survey, measure, rehearse, record ([README.md](README.md)). The plan
is [ROADMAP.md](ROADMAP.md); what shipped is `CHANGELOG.md`. Every task routes through the skill
[black-temple-development](.claude/skills/black-temple-development/SKILL.md): find the task's
row, read the one file it names, follow it.

## Commands

```bash
uv run python tools/verify.py               # every gate, one pass/fail table
uv run python tools/verify.py --only mypy   # one gate; --list names them
uv run pytest tests/test_package.py -k name # one test file, one test
uv run ruff check --fix; uv run ruff format # lint and format
```

## Operating principles

1. **Flag uncertainties — ask, don't assume.** Validate a request against the repository's patterns
   and flag a conflict. Unattended and not ask-first: take the most reasonable reading, record it.
2. **Roles.** The session designs, signs off, writes briefs and owns the ask-first gates and the done
   gate: it reads the diff and runs the verify command itself. The `implementer` writes, the `reader`
   reads, the `reviewer` reviews. A small edit (one file, about 20 changed lines, no ask-first item,
   no new logic) the session makes itself. Roles and briefs:
   [recipes.md](.claude/skills/black-temple-development/references/recipes.md#roles).
3. **Be concise** — but never drop a confidence label on an architectural call, a pattern-conflict
   flag, for/against on a non-trivial approach, or a better approach when one exists.
4. **Modular, one source of truth.** Surgical changes over sweeping refactors; pointers over copies.

## Hard rules

Short form; the full form and its reasons are in
[conventions.md](.claude/skills/black-temple-development/references/conventions.md#hard-rules).

- **R1** Registries (operators, betrayals, runners, outcomes, finding kinds, exit codes, format
  versions) are imported, never hardcoded.
- **R2** Shared helpers are reused, never re-implemented; console output uses the message helpers.
- **R3** Black Temple itself never changes the setup under test: a trial runs in a disposable copy,
  which is not a sandbox, and always ends.
- **R4** No files the user didn't ask for; every test lives under `tests/`.
- **R5** Nothing is spent or sent unannounced: a model only through a runner, within the budget.
- **R6** A format change updates its reference first and, unless it only adds an optional field,
  bumps its version; from the 0.1.0 tag on an older file is still read or refused with a clear error.
- **R7** Docs move with the code.
- **R8** Entry points hold only their flow; logic lives in private `_*.py` modules; the public API is
  what `black_temple/__init__.py` exports.
- **R9** A secret is never shown or recorded: not in a record, a report, a log or an error message.
- **R10** A betrayal carries a canary, never a payload.

## Ask first

Stop and ask the owner before changing any of these
([why](.claude/skills/black-temple-development/references/conventions.md#ask-first)):

- the formats: the experiment file (`black-temple.toml`), the record and the report schema;
- the outcomes, the decision and verdict rules and exit codes;
- public API and CLI signatures, and the compatibility promise (`docs/compatibility.md`);
- a new runtime dependency or a changed lower bound;
- anything that lets a trial change the setup under test, exceed the budget or plant a payload;
- publishing a release;
- the guidance machinery and CI: `CLAUDE.md`, `.claude/{settings.json,agents,hooks,rules,skills}`,
  `evals/`, `tools/{check_*,_toolkit,verify,release_notes}.py`,
  `.github/{workflows,rulesets,dependabot.yml}`, `.pre-commit-config.yaml`, `.gitleaks.toml`.

## Workflow for any change

1. Understand the request; restate it if it is ambiguous.
2. Route through the skill and read the routed file.
3. Grep the established pattern before writing new code; validate against the rules, flag conflicts.
4. Implement (or brief the `implementer`).
5. Update the changed area's docs (R7).
6. Simplicity audit, then the `reviewer` agent on every diff beyond a small edit; draft pull requests and
   stop rule: [recipes.md](.claude/skills/black-temple-development/references/recipes.md#orchestration).
7. Run the verify command ([Commands](#commands)) once per commit, at the done gate: after the last fix.
8. `/clear` before an unrelated task; one fresh session per roadmap phase.

## Compact instructions

Keep the owner's decisions, the task and its acceptance criteria, the files changed and what is left
to do, and the output of any failing check. Drop file dumps and finished exploration.
