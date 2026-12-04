# Conventions

The rules every code change follows. `CLAUDE.md` carries their short form; this file is the full
form. What a checker enforces mechanically is in [checkers.md](checkers.md).

Contents: [Hard rules](#hard-rules) · [Ask first](#ask-first) · [Module layout](#module-layout) ·
[Error handling](#error-handling) · [Typing](#typing) · [Simplicity audit](#simplicity-audit)

## Hard rules

**R1 — Registries are imported, never hardcoded.** Check kinds, outcomes and severities, exit codes, and
format versions each have one registry module (see [architecture.md](architecture.md#module-map)).
Code that needs a kind name, an outcome or a version imports it from there. *Why:* a value written
in two places drifts. *Checked:* C6 for version constants; review for the rest.

**R2 — Shared helpers are reused, never re-implemented.** Before writing a helper, grep for one
([recipes.md](recipes.md#grep-before-coding)). Console output goes through the message helpers in
`black_temple._messages` ([style.md](style.md#console-messages)). *Why:* one behaviour per concern,
one place to fix it. *Checked:* C1 for output; review for the rest.

**R3 — A check observes and never changes, and it always ends.** No check writes, creates, deletes,
moves, installs or repairs anything; "is it writable?" is answered from permissions, never with a
probe file. A program is started only through the runner in `_exec.py` (no shell, an argument list,
a timeout, capped output), and a file is written only by `_output.py`, for a report the user asked
for. Every check has a timeout; one that cannot be evaluated is an `error` result, never a pass and
never a hang. *Why:* a tool run before every job, on every machine, must be safe to run blind.
*Checked:* C2; the timeout by tests.

**R4 — No files the user didn't ask for; every test lives under `tests/`.** No stray notes, scripts,
summaries or example files. Scribe notes stay outside the repository tree. *Checked:* C5 for tests.

**R5 — No network unless the plan declares it; the tests are offline.** Only a network check opens a
connection, and only to the host its plan entry names. No telemetry, no update check, no download.
Tests run with sockets disabled (`pytest-socket`). *Checked:* C3, and `--disable-socket` in the
pytest configuration.

**R6 — Format changes are versioned.** The plan-format version (what a `black-temple.toml` may hold)
and the report-schema version (the JSON report) are separate. Changing either bumps its version and
updates its published reference; from the 0.1.0 tag on, a plan in an earlier format is still read,
or refused with a clear error, with a compatibility test. Follow
[changing-the-plan-format.md](workflows/changing-the-plan-format.md) or
[changing-the-report-schema.md](workflows/changing-the-report-schema.md). *Why:* a plan committed
today must still run, or be refused clearly, tomorrow; a tool that parses a report must know what
it is reading.

**R7 — Docs move with the code.** A change in a documented area changes its doc in the same pull
request. *Checked:* `check_docs_sync.py`; `[skip-docs]` on its own line in a commit body is the
escape hatch, for changes with no user-visible effect.

**R8 — Entry points hold only their flow.** The CLI (`black_temple/__main__.py`) parses arguments,
calls private modules and maps results to output and exit codes. Logic lives in private `_*.py`
modules. The public API is exactly what `black_temple/__init__.py` lists in `__all__`.
*Checked:* C4 and C7.

**R9 — A secret is never shown.** The value of an environment variable, the content of a file and
the credentials in a URL never enter a result, a report, a log or an error message; a result says
*that* a value is missing or does not match, never what it is. A URL that carries credentials is
refused, not masked. *Why:* reports are pasted into tickets and CI logs. *Checked:* tests that
plant a secret and search every output for it; the warden's redaction is the last line of defence,
not the first.

## Ask first

Stop and ask the owner, in the [decision format](recipes.md#decision-format), before changing:

| Item | Why it is gated |
|---|---|
| The plan format (`black-temple.toml`) | Users' committed plans depend on it |
| The report schema | Tools parse it, and it is a published format |
| The outcomes, the verdict rule and exit codes | Pipelines branch on them |
| Public API and CLI signatures | The compatibility promise covers them |
| A new runtime dependency or a changed lower bound | Every user installs it; today there is none |
| Anything that lets a check change the system or reach the network undeclared | It is the promise the tool is trusted for |
| Publishing a release | Public and irreversible |
| The guidance machinery and CI (`CLAUDE.md`, `.claude/settings.json`, `.claude/agents/`, `.claude/hooks/`, `.github/workflows/`, `.pre-commit-config.yaml`, `.gitleaks.toml`) | They govern every later change |

`.claude/settings.json` turns most of these into permission prompts; the list here binds even where
no prompt appears.

## Module layout

- `src/` layout: the package is `src/black_temple/`, so tests import the installed package, never the
  checkout.
- One concept per private module; a module that grows a second concept splits.
- `black_temple/__init__.py` re-exports the public names and declares `__all__`; nothing else is public.
- One module per family of check kinds under `_checks/`; a kind registers itself in the registry and
  nothing else branches on its name.
- Tests mirror the module they cover: `tests/test_<module>.py`; checker tests live in `tests/tools/`.

## Error handling

- Every error the library raises derives from `BlackTempleError` in `black_temple._errors`; the public
  hierarchy is part of the compatibility promise.
- A message has the shape in [style.md](style.md#console-messages).
- A message never holds a secret (R9).
- An exception inside a check never escapes the engine: it becomes an `error` result. Errors in
  the plan itself are raised, wrapped at the boundary: `raise PlanError(...) from err`.
- No bare `except`, no `except Exception: pass`. Catch the narrowest type.
- Validate input at the public boundary; private code may assume valid input.

## Typing

- `mypy --strict` passes on `src/`, `tools/`, `tests/` and the hooks.
- No `Any` in a public signature. A `# type: ignore[code]` names its code and carries a reason.

## Simplicity audit

Before the `reviewer` runs, the author answers each question for the diff:

1. Is there code that nothing calls yet?
2. Is there a parameter, option or abstraction with a single use?
3. Does a helper duplicate one that exists?
4. Can a branch, a class or a module go without losing a requirement?
5. Is every comment still true, and does it say *why*?
6. Did the change touch anything outside its stated scope?
