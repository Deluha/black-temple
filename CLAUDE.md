# Project Black Temple — operating contract

Preflight readiness checks as code ([README.md](README.md)). The plan is [ROADMAP.md](ROADMAP.md);
what shipped is `CHANGELOG.md`. Every task routes through the skill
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
   and flag a conflict instead of silently complying.
2. **Roles.** The session designs, signs off, writes briefs and owns the ask-first gates and the done
   gate: it reads the diff and runs the verify command itself. The `implementer` writes, the `reader`
   reads, the `reviewer` reviews. A small edit (one file, about 20 changed lines, no ask-first item,
   no new logic) the session makes itself. Roles and briefs:
   [recipes.md](.claude/skills/black-temple-development/references/recipes.md#roles).
3. **Be concise** — but never drop a confidence label on an architectural call, a pattern-conflict
   flag, or a better approach when one exists.
4. **Modular, one source of truth.** Surgical changes over sweeping refactors. A pointer replaces a
   second copy of a fact.

## Hard rules

Short form; the full form and its reasons are in
[conventions.md](.claude/skills/black-temple-development/references/conventions.md#hard-rules).

- **R1** Registries (check kinds, outcomes, exit codes, format versions) are imported, never
  hardcoded.
- **R2** Shared helpers are reused, never re-implemented; console output goes through the message
  helpers.
- **R3** A check observes and never changes, and it always ends: read-only, with a timeout.
- **R4** No files the user didn't ask for; every test lives under `tests/`.
- **R5** No network unless the plan declares it; the tests are offline.
- **R6** A plan-format or report-schema change bumps its version and updates its published
  reference; from the 0.1.0 tag on an older plan is still read, or refused with a clear error.
- **R7** Docs move with the code.
- **R8** Entry points hold only their flow; logic lives in private `_*.py` modules; the public API is
  what `black_temple/__init__.py` exports.
- **R9** A secret is never shown: not in a result, a report, a log or an error message.

## Ask first

Stop and ask the owner before changing any of these
([why](.claude/skills/black-temple-development/references/conventions.md#ask-first)):

- the plan format (`black-temple.toml`) and the report schema;
- the outcomes, the verdict rule and exit codes;
- public API and CLI signatures;
- a new runtime dependency or a changed lower bound;
- anything that lets a check change the system or reach the network undeclared;
- publishing a release;
- the guidance machinery and CI: `CLAUDE.md`, `.claude/settings.json`, `.claude/agents/`,
  `.claude/hooks/`, `.github/workflows/`, `.pre-commit-config.yaml`, `.gitleaks.toml`.

## Workflow for any change

1. Understand the request; restate it if it is ambiguous.
2. Route through the skill and read the routed file.
3. Grep the established pattern before writing new code.
4. Validate against the rules above; flag conflicts.
5. Implement (or brief the `implementer`).
6. Verify with the verify command ([Commands](#commands)).
7. Update the changed area's docs (R7).
8. Simplicity audit, then the `reviewer` agent on every non-trivial diff.
9. `/clear` before an unrelated task.

## Compact instructions

Keep the owner's decisions, the task and its acceptance criteria, the files changed and what is left
to do, and the output of any failing check. Drop file dumps and finished exploration.
