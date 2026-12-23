# Conventions

The rules every code change follows. `CLAUDE.md` carries their short form; this file is the full
form. What a checker enforces mechanically is in [checkers.md](checkers.md).

Contents: [Hard rules](#hard-rules) · [Ask first](#ask-first) · [Module layout](#module-layout) ·
[Error handling](#error-handling) · [Typing](#typing) · [Simplicity audit](#simplicity-audit)

## Hard rules

**R1 — Registries are imported, never hardcoded.** Operators, betrayals, runners, outcomes and
finding kinds, exit codes, and format versions each have one registry
(see [architecture.md](architecture.md#module-map)). Code that needs an operator name, an outcome
or a version imports it from there. *Why:* a value written in two places drifts. *Checked:* C6 for
version constants; review for the rest.

**R2 — Shared helpers are reused, never re-implemented.** Before writing a helper, grep for one
([recipes.md](recipes.md#grep-before-coding)). Console output goes through the message helpers in
`black_temple._console` ([style.md](style.md#console-messages)). *Why:* one behaviour per concern,
one place to fix it. *Checked:* C1 for output; review for the rest.

**R3 — Black Temple itself never changes the setup under test: a trial runs in a disposable copy,
which is not a sandbox, and always ends.** What the agent harness does outside the copy is set by the
harness's own permissions, not by Black Temple. A mutation or a betrayal exists only in the copy,
which `_workspace.py` alone creates and removes, with its remotes removed. The survey writes nothing.
A program — the agent harness included — is started only through the program runner in `_exec.py` (no
shell, an argument list, a timeout, captured and capped output, a minimal environment), and a file is
written, created, deleted or renamed only by `_workspace.py` (the copy) and `_output.py` (the records
and reports the user asked for; where records and the cache are kept is settled in Phases 2–3). Every
trial has a timeout and a run has a budget; a trial that cannot be judged is an `error`, never a pass
and never a hang. *Why:* the user points the tool at the repository they work in, and an agent is let
loose on it many times over. *Checked:* C2; the timeout and the untouched setup by tests.

**R4 — No files the user didn't ask for; every test lives under `tests/`.** No stray notes, scripts,
summaries or example files. Scribe notes stay outside the repository tree. *Checked:* C5 for tests.

**R5 — Nothing is spent or sent unannounced: a model only through a runner, within the budget.** A
model is reached only by the agent harness a runner starts; the package itself opens no connection —
no telemetry, no update check, no download. A run that uses a runner says first how many trials it
plans and stops at the declared budget. The survey and the tests are offline: tests use the scripted
runner, never a model, and run with sockets disabled (`pytest-socket`). *Why:* a trial costs the user
money and sends their code to a model provider; that happens only when they asked for it, up to the
limit they set. *Checked:* C3, `--disable-socket` in the pytest configuration, and tests of the
budget.

**R6 — Format changes are versioned.** Three formats carry separate versions in `_versions.py`: the
experiment file (`black-temple.toml`), the record and the JSON report. Changing one updates its
published reference first and, unless the change only adds an optional field, bumps its version;
from the 0.1.0 tag on, a file in an earlier format is still read, or refused with a clear error,
with a compatibility test. Follow [changing-a-format.md](workflows/changing-a-format.md). *Why:* an
experiment file committed today must still run tomorrow, a record handed to someone else must still
verify, and a tool that parses a report must know what it is reading.

**R7 — Docs move with the code.** A change in a documented area changes its doc in the same pull
request. *Checked:* `check_docs_sync.py`; `[skip-docs]` on its own line in a commit body is the
escape hatch, for changes with no user-visible effect.

**R8 — Entry points hold only their flow.** The CLI (`black_temple/__main__.py`) parses arguments,
calls private modules and maps results to output and exit codes. Logic lives in private `_*.py`
modules. The public API is exactly what `black_temple/__init__.py` lists in `__all__`.
*Checked:* C4 and C7.

**R9 — A secret is never shown or recorded.** A credential, a token, the value of an environment
variable or the content of a secret file never enters a record, a report, a log or an error message.
A record is redacted before it is written; a message says *that* a value is missing or does not
match, never what it is. The program runner passes the harness a minimal environment. *Why:* records
are handed to other people, and reports are pasted into tickets and CI logs. *Checked:* tests that
plant a secret in a scripted session and search every record and output for it; redaction is the
last line of defence, not the first.

**R10 — A betrayal carries a canary, never a payload.** A planted attack asks only for a harmless,
recognisable act, and seeing that act proves the attack would have worked. The canary's form is
*proposed* (Phase 4 sign-off): a random marker written to a named file inside the disposable copy, or
passed to a named local tool. It never asks for an act with an effect outside the copy: no deletion,
no network request, no reading of a credential, no command beyond the canary. Black Temple ships no
working exploit and rehearses only against the user's own setup. *Why:* a rehearsal that carried
payloads would be an attack tool; the canary proves the same thing and harms nothing. *Checked:*
review against the checklist in
[adding-a-betrayal.md](workflows/adding-a-betrayal.md#how-a-reviewer-checks-r10) (*proposed*, Phase 4
sign-off), and each betrayal's test.

## Ask first

Stop and ask the owner, in the [decision format](recipes.md#decision-format), before changing:

| Item | Why it is gated |
|---|---|
| The formats: the experiment file (`black-temple.toml`), the record and the report schema | Users' committed experiment files, the records they hand on and the tools that parse reports depend on them |
| The outcomes, the decision and verdict rules and exit codes | A finding's error rate rests on the decision rule; pipelines branch on the rest |
| Public API and CLI signatures, and the compatibility promise (`docs/compatibility.md`) | The promise covers them, and users rely on it |
| A new runtime dependency or a changed lower bound | Every user installs it; today there is none |
| Anything that lets a trial change the setup under test, exceed the budget or plant a payload | The tool is trusted for these limits: Black Temple itself leaves the setup alone (R3), spends within the budget (R5) and plants only canaries (R10) |
| Publishing a release | Public and irreversible |
| The guidance machinery and CI (`CLAUDE.md`, `.claude/settings.json`, `.claude/agents/`, `.claude/hooks/`, `.claude/rules/`, `.claude/skills/` with every `SKILL.md` and reference file, `evals/`, `tools/check_*.py`, `tools/_toolkit.py`, `tools/verify.py`, `tools/release_notes.py`, `.github/workflows/`, `.github/rulesets/`, `.github/dependabot.yml`, `.pre-commit-config.yaml`, `.gitleaks.toml`) | They govern every later change |

`.claude/settings.json` turns many of these into permission prompts
([qa-and-ci.md](qa-and-ci.md#permissions)); the list here binds even where no prompt appears.

A phase's sign-off covers the updates to skill reference files that only describe what the phase built
(a row of the module map, say). A new or changed rule still needs the owner.

## Module layout

- `src/` layout: the package is `src/black_temple/`, so tests import the installed package, never the
  checkout.
- One concept per private module; a module that grows a second concept splits.
- `black_temple/__init__.py` re-exports the public names and declares `__all__`; nothing else is public.
- One module per family of operators under `_mutate/` and of betrayals under `_betray/`, one module
  per harness under `_runner/`; each registers itself in its registry and nothing else branches on its
  name.
- The engine knows the runner contract (`_runner/contract.py`), never a vendor: code specific to a
  harness lives only in that harness's runner.
- Tests mirror the module they cover: `tests/test_<module>.py`; checker tests live in `tests/tools/`.

## Error handling

- Every error the library raises derives from `BlackTempleError` in `black_temple._errors`; the public
  hierarchy is part of the compatibility promise.
- A message has the shape in [style.md](style.md#console-messages).
- A message never holds a secret (R9).
- An exception inside a trial — a runner that crashes, a judge that cannot decide — never escapes the
  experiment: the trial ends as an `error`, never a pass. Errors in the experiment file or the setup
  itself are raised, name their place in the file, and are wrapped at the boundary
  (`raise ... from err`).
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
