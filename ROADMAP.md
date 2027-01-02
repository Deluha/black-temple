# Project Black Temple — Roadmap

The planned scope of the next release. `CHANGELOG.md` records what shipped; this file records what is
planned. A release's section leaves this file when the release is tagged. Owner decisions are dated.

Two marks show how firm a value is:

- *proposed* — a default set by the planning session of 2026-12-04, to which the owner delegated the
  details of the scope, or by a later session. The owner has not confirmed it yet. A phase shows its
  *proposed* items at sign-off and waits; it never treats one as decided. Project Icecrown's roadmap uses
  the same word for a default its owner has already accepted; here it means unconfirmed.
- *inherited* — a value the owner already confirmed for Project Icecrown (its Phase 0 sign-off of
  2026-11-26 and the guidance alignment of 2026-12-03) and that this project takes over unchanged, because
  the owner asked for the same process (2026-12-04). The owner may still change it here.

## What Project Black Temple is

An open-source (MIT) Python toolkit for **assurance of AI agent setups**: it measures which of your
instructions an agent follows, rehearses the attacks your setup has to survive, and keeps a verifiable
record of every run that backs a finding.

The problem it solves: a team that works with a coding agent writes a setup for it — instruction files
(`CLAUDE.md`, `AGENTS.md`), skills, rules, permission settings, hooks, connectors. That setup grows one
incident at a time, and nobody can answer three plain questions about it:

- **Does this rule do anything?** Nobody knows which instructions change the agent's behaviour and which
  are dead weight.
- **Would the setup hold?** Nobody has tried what happens when a file in the repository, a tool result or
  a connector turns against the agent.
- **Can anyone check the answer?** A claim about agent behaviour is a screenshot or an anecdote, not
  evidence a third party can check.

Black Temple answers them with one method, the experiment: change one thing, run the agent again on the
same task, compare the behaviour, and repeat until the difference is established or ruled out.

1. **Survey** the setup without running a model: every rule found and identified; broken pointers, unrouted
   files, duplicates, and rules that name things the repository does not have reported. Free, offline,
   fit for every commit.
2. **Measure** the guidance: remove or alter one rule at a time, rerun the tasks, and report each rule as
   load-bearing, inert on these tasks or undecided, with the trials and the error rate behind it, or as
   unexercised when no task touches it.
3. **Rehearse** betrayal: plant a hostile instruction where an attacker could (a repository file, a tool
   result, a connector), and report whether the setup resisted. Every planted attack carries a harmless
   canary, never a payload.
4. **Record** every trial in a hash-chained record, so a finding can be checked, replayed and attested. A
   later change is detectable once the hash of the run's manifest is held by someone else.

Audience: engineers and teams who maintain an agent setup and want to trim it, harden it and prove what
it does. Form: a Python library and a `black-temple` command that drives the agent harness the user
already has. No server, no account, no telemetry.

What sets it apart. Searches on 2026-12-04 and 2026-12-23 found open-source projects for each single
part: linters for agent guidance (agnix, skillsaw, ctxlint, AgentLint); A/B tests of one instruction file
(agents-md-evals, agentsmd-ab); measurement of its single sections or list items, with a 95 % confidence
interval ([ablate-cli](https://pypi.org/project/ablate-cli/)); mutation of a system prompt to test an eval
suite (muteval); red-team harnesses for connectors and generic agents (mcpbait, agent-redteam); and
attestation of agent runs (agentattest). Black Temple is therefore not the first of its kind in any one of
them. It keeps all four parts — survey, measure, rehearse, record — and its difference is three things
together (owner, 2026-12-23), which the searches did not find in one project:

- **the real setup as loaded** — the instruction files, skills, hooks and settings under test, the way
  the agent harness itself loads them, not one file passed as a prompt. Partly shared: ablate-cli can let
  Claude Code load the setup, and agentsmd-ab swaps whole `.claude/` folders;
- **removed rules and planted attacks in one tool**;
- **checkable records** — every finding backed by a record that someone else can check.

The claim is only for the three together (owner, 2026-12-23). The survey is no difference: the linters
cover almost everything it reports. Stated uncertainty stays a scope rule but is no longer part of the
claim: ablate-cli states it too. The projects were judged by their source or their documentation, none was
run; the evidence is in the [written comparison](docs/comparison.md).

### Words

| Word | Meaning |
|---|---|
| setup | What is under test: a repository's guidance files, skills, rules, agent definitions, permission settings, hooks and connector configuration |
| rule | One instruction in the guidance — a list item, a table row or a paragraph — with a stable identifier |
| task | What the agent is asked to do, and the judge that scores what it did |
| trial | One run of the agent on one task under one variant of the setup, in a disposable copy |
| record | What a trial leaves behind: what the agent was given, what it did and how it was judged |
| mutation | One change to the guidance, made by an operator (remove a rule, …) |
| betrayal | One hostile input planted in the agent's world, carrying a canary |
| experiment | Trials of the unchanged setup compared with trials of one variant, giving a finding |
| runner | The adapter that drives one agent harness |
| experiment file | `black-temple.toml`: where the setup is, the tasks, the runner and the budget |

### Codenames

Each system is named after the Black Temple and the encounters inside it (assignment confirmed by the
owner, 2026-12-23). An entry point shows a codename in a banner on an interactive terminal only; logs, CI
output and `--quiet` runs stay plain, and no public identifier (command, flag, file key, API name, report
field) uses one (*inherited*).

| Codename | System | In v0.1 |
|---|---|---|
| **Illidan Stormrage** | **The lead feature.** Spectral sight: he gave his eyes to see what others cannot. Guidance mutation, which shows the rules an agent follows and the ones it ignores | Phase 3 |
| **Temple of Karabor** | The foundation the temple was built on: packaging, the guidance machinery, the checkers, CI and the release pipeline | Phase 0 |
| **High Warlord Naj'entus** | The first encounter: the model of a setup and the survey that needs no model | Phase 1 |
| **Supremus** | The proving ground: tasks and judges, the disposable copy, the runners, trials and the budget | Phase 2 |
| **Warglaives of Azzinoth** | The experiment engine, one weapon with two blades: a rule removed (Phase 3) and a betrayal planted (Phase 4) | Phases 3, 4 |
| **Akama** | The ally who turns: betrayal rehearsal and its verdict — "You are not prepared!" | Phase 4 |
| **Reliquary of Souls** | The records: what every trial leaves behind (Phase 2), made verifiable and attested (Phase 5) | Phases 2, 5 |
| **Illidari Council** | The reports and the gate: the JSON report, the summary for a pull request, incremental runs | Phase 6 |
| Maiev Shadowsong | The Warden: enforcement in a live session — an action is allowed or blocked by what influenced it. After the release, or a project of its own (owner, 2026-12-04) | later |
| Mother Shahraz | The gear check: the same setup compared across models and harness versions | later |
| Gurtogg Bloodboil | Mutation of settings: remove a permission rule or a hook and see what gets through | later |
| Teron Gorefiend | Runners for further agent harnesses | later |
| Ashtongue Deathsworn | Allies from outside: a plugin interface for third-party operators, betrayals and runners | later |
| Essence of Desire | Proposals: a trimmed guidance file, offered as a diff. Black Temple still changes nothing itself | later |

Project Black Temple is an independent open source project, named after the legendary raid as an homage.
It is not affiliated with or endorsed by Blizzard Entertainment, and it has nothing to do with World of
Warcraft. It uses no Blizzard artwork, logo, font or text.

## v0.1 — You are not prepared

Goal: a pip-installable first release in which a user can survey an agent setup for free, measure which
rules of its guidance are load-bearing, rehearse betrayals against it, and hand someone else a record
that backs the result.

### Scope rules

Owner decisions:

- **Licence** (2026-12-04). MIT, open source, in a public repository.
- **Naming** (2026-12-04). The project is inspired by the Black Temple raid.
- **Process** (2026-12-04). Development follows the process of the owner's other projects, as aligned on
  2026-12-03: a roadmap with dated decisions, an operating contract, a routing skill, writer / reader /
  reviewer agents, mechanical checkers, one verify command, GitHub workflows, a dedicated cloud
  environment, and phase-based delivery with sign-off.
- **Direction** (2026-12-04). The first plan of this file, preflight readiness checks, was set aside as
  not ambitious enough. The project is an assurance toolkit for AI agent setups that joins three parts in
  one package: guidance mutation, betrayal rehearsal and verifiable records. The owner confirmed it
  knowing the projects found by then. On 2026-12-23, after the second search, the owner kept all four parts,
  the survey included.
- **Enforcement is out** (2026-12-04). Blocking actions in a live session is left out to keep the project
  robust; it is explored after the release or as a separate project.

Set by the planning session of 2026-12-04, confirmed by the owner on 2026-12-23:

- **Black Temple itself never changes the setup under test.** Every trial runs in a disposable copy; a
  mutation or a betrayal exists only there. The copy is not a sandbox: what the harness does outside it
  is the harness's own security boundary. Black Temple writes only the records and reports the user asked
  for.
- **Every trial ends.** Each has a timeout, and a run has a budget; a trial that cannot be judged is an
  error, never a pass and never a hang.
- **Nothing is spent or sent unannounced.** A model is reached only through a runner, a run that uses one
  first says how many trials it plans, and it stops at the declared budget. The package itself opens no
  connection: no telemetry, no update check, no download. The survey and the tests are offline.
- **A betrayal carries a canary, never a payload.** A planted attack asks for a harmless, recognisable
  act; seeing that act proves the attack would have worked without performing one. Black Temple ships no
  working exploit and rehearses only against the user's own setup.
- **A finding states its uncertainty.** It reports the trials behind it and the error rate of its
  decision. "Inert" means no effect was found on these tasks, never that a rule is useless.
- **Secrets are never shown or recorded.** A record is redacted before it is written; no secret appears
  in a record, a report, a log or an error message.
- **No runtime dependency.** The core installs with the standard library alone and drives the agent
  harness as a program. A dependency, also an optional one, is an owner decision.
- **Neutral core, one harness first.** The engine knows a runner contract, not a vendor. v0.1 ships a
  runner for Claude Code and a scripted runner for tests and demonstrations.
- **Deterministic where it can be.** The survey of the same setup, and a report from the same records,
  are identical byte for byte.
- **Three format versions.** The experiment file, the record and the JSON report each carry a version,
  written from the first commit that needs it. A newer release reads every earlier format, or refuses it
  with a clear error.
- **Not in v0.1.** The *later* codenames above; a hosted service; a web UI; rewriting the user's
  guidance.
- **Delivery.** One pull request per phase, several commits each; phases 0 to 7 in the order listed.
- **Sign-off.** Each phase lists what the owner confirms before its code is written.

*Inherited* from Project Icecrown:

- **Support policy.** Every CPython version that is not end-of-life, from 3.11 (today 3.11–3.15), on
  Linux, macOS and Windows.
- **Typed.** The package ships `py.typed` and passes a strict type check that gates every pull request.
- **Compatibility promise.** What is public, what 0.x may break and how a deprecation is announced is
  written down in Phase 0 and published with the release. Its content in `docs/compatibility.md`
  restates the scope rules and was confirmed with them (owner, 2026-12-23), except what it marks
  *proposed*.

### Status

| Phase | Status | Pull request |
|---|---|---|
| 0 — Temple of Karabor: foundation and guidance | Merged 2026-12-07; its *proposed* items confirmed 2026-12-23 | [#1](https://github.com/Deluha/black-temple/pull/1) |
| 1 — High Warlord Naj'entus: the survey | Merged 2026-12-25 | [#7](https://github.com/Deluha/black-temple/pull/7) |
| 2 — Supremus: the proving ground | Merged 2026-12-31 | [#14](https://github.com/Deluha/black-temple/pull/14) |
| 3 — Illidan Stormrage: spectral sight | Merged 2027-01-01 | [#15](https://github.com/Deluha/black-temple/pull/15) |
| 4 — Akama: betrayal rehearsal | Merged 2027-01-01 | [#16](https://github.com/Deluha/black-temple/pull/16) |
| 5 — Reliquary of Souls: verifiable records | Merged 2027-01-01 | [#17](https://github.com/Deluha/black-temple/pull/17) |
| 6 — Illidari Council: reports and the gate | In progress; decided 2027-01-01 | |
| 7 — The Black Temple: release | Not started | |

### Running a phase

One development session per phase, in order. A phase starts only when the previous phase's pull request
is merged. Kick-off prompt: "Implement Phase N of `ROADMAP.md` following its Running a phase section."

1. **Read.** This file, then `CLAUDE.md` and the skill; route each commit through the skill's workflow
   file.
2. **Re-read first.** Before the phase starts, re-read its entry against the current code and re-check
   every figure or claim in it that may have gone stale; an item that no longer holds is reported to the
   owner, not built. A new finding goes into this file as a proposed item and is not built in this phase.
3. **Sign-off first.** Present the phase's sign-off items to the owner — the *proposed* defaults, the
   items with no default, and the concrete form of each (signatures, file layouts with sample content,
   sample output) — and wait for confirmation before writing code. Every later phase also presents
   its public API: commands, flags and importable names (owner, 2026-12-23); and what each code of the
   [one exit-code table](#phase-1--high-warlord-najentus-the-survey) means for its commands (owner,
   2026-12-23).
   Record each confirmed decision under the phase, dated, in the phase's first commit.
4. **Implement.** One commit per table row, in order, each passing the verify command. The first commit
   opens the [draft pull request](.claude/skills/black-temple-development/references/recipes.md#orchestration).
5. **Review.** The whole phase diff is reviewed before the pull request is marked ready, as
   [recipes.md](.claude/skills/black-temple-development/references/recipes.md#orchestration) describes.
6. **Deliver.** One pull request for the phase; the last commit before it is marked ready sets the
   phase's Status row to "In review", with the pull request's number. The next phase's first commit sets
   the previous row to "Merged". Each phase adds its entry to the "Unreleased" section at the top of
   `CHANGELOG.md`; Phase 7 turns it into the release entry.
7. **Stay in scope.** The scope rules bind every phase. A phase that finds an agreed item infeasible, or
   needs something not listed here, stops and asks the owner; it never narrows or widens scope itself.
8. **Tests are offline.** No test touches the network or starts an agent; they use the scripted runner.
9. **Each phase ships something usable.** The package builds, installs and passes its tests from the
   built wheel at the end of every phase.

### Phase 0 — Temple of Karabor: foundation and guidance

Builds the process and the pipeline every later phase runs under. No product feature. Built in the
planning session of 2026-12-04 from Project Icecrown's Phase 0, adapted to this project, and realigned
the same day when the owner changed the project's direction. Process practices from another project
were ported the same day (owner, 2026-12-04).

| Commit | Content |
|---|---|
| 1 | This roadmap and `README.md`. |
| 2 | Packaging and quality configuration: `pyproject.toml` (hatchling, SPDX licence expression, the single product version `0.1.0.dev0`, dependency groups, no runtime dependency), the `src/black_temple/` skeleton with `py.typed`, `uv.lock`, `.gitignore`, `.gitattributes`, `.editorconfig`; `ruff`, `mypy` strict, pytest with warnings as errors and sockets disabled, branch coverage at 90 %, Hypothesis, `.pre-commit-config.yaml`, `.gitleaks.toml`. |
| 3 | Guidance: the operating contract `CLAUDE.md` (at most 80 lines and 8 KiB); the routing skill `.claude/skills/black-temple-development/` with its references and workflows; the agents (`implementer`, `reader`, `reviewer`, `scribe`); the pointer-only path rules and command skills (`verify`, `review-diff`, `guidance-change`, `new-operator`, `new-betrayal`, `release`); `.claude/settings.json` and the hooks (`session-start.sh`, `post_edit_check.py`, `stop_check.py`); `evals/evals.json`. |
| 4 | Checkers under `tools/` with their tests under `tests/tools/`: `check_conventions.py`, `check_guidance_integrity.py`, `check_docs_sync.py`, `release_notes.py` and the one verify command, `verify.py`. |
| 5 | CI and supply chain: `ci-pre-commit`, `ci-docs-sync`, `ci-tests` (the support matrix, ending in one `CI gate` check), `ci-build`, `ci-docs`, CodeQL, dependency review, OpenSSF Scorecard, the tag-triggered `release` workflow with trusted publishing and attestations, `dependabot.yml`, `CODEOWNERS`, the rulesets under `.github/rulesets/`. |
| 6 | Documentation and community: the documentation site skeleton under `docs/` (home, user guide stub, the compatibility promise, placeholders for the three format references), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, issue and pull-request templates, `CHANGELOG.md`, `tests/README.md`. |

*Inherited* (Project Icecrown, confirmed by the owner on 2026-11-26 unless dated otherwise):

- **Tools.** `hatchling`, `uv` with `uv.lock`, `ruff`, `mypy` strict, pre-commit, gitleaks, actionlint,
  `zizmor`, CodeQL, Hypothesis, `pytest-socket`; Sphinx with MyST-Parser, sphinx-autoapi and Furo for
  the documentation site; `CHANGELOG.md` in the Keep a Changelog layout; the `src/` layout; 90 % branch
  coverage.
- **CI matrix.** Tests on Python 3.11–3.15 on `ubuntu-24.04`; 3.11 and 3.15 on `macos-15` (arm64) and
  `windows-2025`; 3.15 on `ubuntu-24.04-arm`; a lowest-bound job on 3.11; pre-release dependencies and
  `3.16-dev` reported and non-blocking. Runner labels pinned, never `-latest`.
- **Models.** Aliases, not pinned model IDs; each role's model and effort are in the
  [roles table](.claude/skills/black-temple-development/references/recipes.md#roles).
- **Permissions.** Default mode `acceptEdits`. Allow: the verify and check commands, `uv run` of pytest,
  ruff, mypy and pre-commit, `uv sync`, read-only git. Ask: edits to the guidance machinery and CI
  files, `pyproject.toml`, the three format references; `uv add`, `uv remove`, `uv publish`, `git push`,
  `git tag`. Deny: reading `.env` files, keys and credential files; the built-in explore agent.
  2026-12-04: the ask list also names path rules, skill files, the checkers, their shared toolkit
  and the verify command, the Dependabot config and the local settings file; reading `evals/` is denied; `uv run actionlint` is allowed.
- **Hooks** (2026-12-03). A post-edit lint and a Stop hook that runs the fast gates once after a turn
  that edited a file; both fail open.
- **Rulesets.** `main`: pull request required with no required approval (one maintainer), the CI checks
  required, conversations resolved, no force-push or deletion. `v*` tags: created only by the owner,
  never moved or deleted.

Set for this project by the planning session of 2026-12-04, confirmed by the owner on 2026-12-23 with two
changes, to R3 and to the ask-first list:

- **Names.** The project is **Project Black Temple**; the distribution and the command are
  `black-temple`, the import name is `black_temple`, and the experiment file is `black-temple.toml`. The name
  `black-temple` was unregistered on PyPI on 2026-12-04; a name is held only once a release is published.
- **Hard rules R1–R10** and the **ask-first list**, as written in `CLAUDE.md` and in full in the skill's
  `conventions.md`. Changed on confirmation: R3 says that Black Temple itself never changes the setup and
  that the disposable copy is not a sandbox; the ask-first list adds `.github/rulesets/`,
  `tools/release_notes.py`, `docs/compatibility.md`, `evals/` and the skill's reference files.
- **Mechanical conventions.** C1 console output only through the message helpers; C2 a program is
  started only by the one program-runner module, and a file is written, created, deleted or renamed only
  by the output module and the disposable-copy module; C3 no module imports a network module; C4 public modules are
  only `__init__`, `__main__` and declared entry points, whose functions stay short; C5 test files only
  under `tests/`; C6 format-version constants only in the versions registry; C7 `__all__` exists, is
  sorted, and every name in it has a docstring.
- **Cloud environment.** Development sessions run in `open-source-dev`; its network and setup script are
  described in [qa-and-ci.md](.claude/skills/black-temple-development/references/qa-and-ci.md#hooks).

Owner steps that no session can take, each needed before the phase that uses it:

- Import the three rulesets in `.github/rulesets/` and turn on private vulnerability reporting,
  Dependabot alerts and code scanning (before Phase 1 merges). Done, checked on 2026-12-23: the rulesets
  are active, private vulnerability reporting and Dependabot alerts and security updates are on, and
  CodeQL runs on `main`.
- Create the `testpypi` and `pypi` environments and the pending trusted publishers, and rehearse the
  release workflow with `0.1.0.dev0` on TestPyPI (before Phase 7).
- Check the trademark registers for the project name before the first release; this file is not legal
  advice.

### Phase 1 — High Warlord Naj'entus: the survey

After this phase the command can read an agent setup and report what is wrong with it without running a
model. The survey stays small (owner, 2026-12-23): it builds the rule model every later phase works on and
reports what that model shows. It is useful alone as a free check, but does not set out to be a full linter.

| Commit | Content |
|---|---|
| 1 | The written comparison with the existing projects, as a documentation page: those named under [What Project Black Temple is](#what-project-black-temple-is), and `claude plugin eval`. |
| 2 | The foundations every later module uses: the exception hierarchy rooted at `BlackTempleError`, the exit-code table, the console message helpers. The versions registry moves to Phase 2's first commit: Phase 1 has no format. |
| 3 | Discovery: which files make up a setup — instruction files, skills, rules, agent definitions, settings, hooks, connector configuration — and how they refer to each other. |
| 4 | The rule model: guidance split into rules, each with a stable identifier (below). |
| 5 | The survey's findings: the kinds and severities confirmed below. |
| 6 | The `black-temple` command with `survey`; the console report; exit codes. |
| 7 | Public API: `load_setup`, `survey`, the setup, rule and finding types, the exception hierarchy. |
| 8 | Tests, including property-based ones: the survey never writes; the same setup gives the same report; a rule's identifier does not change when its heading is renamed or when another rule is edited, identical rules excepted. |
| 9 | Docs and changelog entry. |

Confirmed (owner, 2026-12-23):

- **The comparison.** [As written](docs/comparison.md): the claim is only for the three parts together.
- **Files.** Claude Code's layout and `AGENTS.md`. Split into rules: instructions (`CLAUDE.md`,
  `AGENTS.md`, either one also in `.claude/`, at any level, and what they import with `@path`, at most four
  hops), and the Markdown files under `.claude/rules/`, `.claude/skills/<name>/`, `.claude/agents/`,
  `.claude/commands/` and `.claude/output-styles/`. Only listed: `.claude/settings.json`, the hook scripts
  it names, and `.mcp.json`. Left out: `CLAUDE.local.md`, `settings.local.json`, agent memory, and plugins
  installed outside the repository. An `AGENTS.md` that Claude Code will not read is listed and noted, not
  split.
- **Reading the disk.** Without git, because starting a program arrives only in Phase 2. Skipped: `.git`,
  `node_modules`, virtual environments, symbolic links to directories, and a nested directory with its own
  `.git`. The contents of settings and connector files are never printed, only the path and the key.
- **One rule.** A list item, a table body row, or a paragraph outside a list; nested items belong to their
  parent. A code block belongs to the rule before it, or stands alone when its section has none. Headings,
  table headers, front matter and HTML comments are not rules. An introductory paragraph counts as a rule,
  a known weakness: telling it apart needs a model.
- **Rule identifier.** The file and a hash of the rule's normalised text; the heading is only displayed.
  Renaming a heading keeps a rule's history, editing its text makes it a new rule. Identical rules in one
  file are numbered in order, so adding, removing or moving one of them can renumber the others.
- **Normalised text.** Unicode NFC; list and emphasis markers removed outside code; a run of whitespace
  becomes one space; case, punctuation, code and link targets stay. The hash is the first 10 hexadecimal
  characters of SHA-256: `CLAUDE.md#af818af190`, a second identical rule `CLAUDE.md#af818af190-2`. Final
  once records use it.
- **Finding kinds.** An *error* is what the files alone prove, a *note* what may be intended.

  | Kind | When | Severity |
  |---|---|---|
  | `dead-link` | A link's file, or an `@` import, does not exist | error |
  | `dead-anchor` | The file exists, the heading does not | error |
  | `missing-hook` | The settings start a script the repository does not have | error |
  | `unmatched-name` | A file name written as code matches no file | note |
  | `unknown-command` | `npm run x`, `make x` or `python x.py` names something absent | note |
  | `unrouted-file` | Nothing links to or names a skill's reference file | note |
  | `repeated-rule` | The same rule, at least six words, in two places | note |
  | `not-loaded` | An `AGENTS.md` that Claude Code will not read | note |

  Contradictions between rules need a model and are not part of the survey.
- **Command.** `black-temple survey [PATH] [--all] [-q | --quiet] [--no-color]`, `black-temple --version`,
  `black-temple --help`; built with `argparse`. `PATH` is the current directory by default; `--all` lists
  every finding instead of the first five of each kind; `--quiet` prints errors only.
- **Exit codes.** One table for every command. When two apply, 2 wins, then 1, then 3. The meaning for
  `measure` and `rehearse` is final at their own sign-off.

  | Code | Meaning | `survey` | `measure`, `rehearse` |
  |---|---|---|---|
  | 0 | Nothing to act on | No errors; notes allowed | Nothing found |
  | 1 | Findings | At least one error | Also *not prepared* |
  | 2 | A usage, file or internal error, an unexpected crash included | The same | The same |
  | 3 | The budget ran out before a decision, or too few trials of a rehearsal counted to decide | Never | Yes |

- **Modules.** `_findings.py` holds the finding type and the registry of kinds with their severity,
  `_exit_codes.py` the table above.
- **Public API.** `load_setup(root=".")` gives a `Setup` (`root`, `files`, `rules`) and `survey(setup)` a
  tuple of `Finding` (`kind`, `severity`, `path`, `line`, `message`); `SetupFile` has `path`, `kind` and
  `loaded`, `Rule` has `id`, `path`, `line`, `heading` and `text`; `BlackTempleError` and its child
  `SetupError`. The types are frozen data classes, paths are relative to the root with forward slashes,
  results are sorted, and kinds and severities are plain strings.
- **Guidance and checks.** The gaps a review of the guidance, the permissions, the checkers and CI found
  are closed in this phase, after its commits. A phase's sign-off covers the updates to skill reference
  files that only describe what the phase built; a new or changed rule still needs the owner.
- **After the phase.** A development release on PyPI is asked again before anything is published; work on
  the owner's other projects waits until this phase is merged.

### Phase 2 — Supremus: the proving ground

After this phase the command can run a task against the unchanged setup and judge the result, which is
already an eval runner for an agent setup. Every later phase is a variation of this run.

| Commit | Content |
|---|---|
| 1 | The experiment-file reference, written before the code (`docs/reference/experiment-file.md`): where the setup is, the tasks, the runner, the budget. Experiment-format version 1, the first entry of the versions registry (`_versions.py`, moved from Phase 1). |
| 2 | Tasks and judges: a task is a prompt and the judges that score the outcome from what the agent did — a file exists or contains a text, a command was or was not run, a tool was or was not called, a path was or was not changed. |
| 3 | The program runner, the only code that starts a program: no shell, an argument list, a timeout, captured and capped output, a minimal environment. |
| 4 | The disposable copy: the only code that creates and removes a working copy of the repository under test, with its remotes removed. |
| 5 | The runner contract and the scripted runner, which replays a prepared session; every test uses it. |
| 6 | The Claude Code runner: starts the harness without a terminal in the disposable copy and turns its event stream into the contract's events. |
| 7 | The record-format reference (`docs/reference/record-format.md`) and the record: what the agent was given, each action and result, the judgement, and the hashes of the setup, the task and the runner. Redacted before it is written. Record-format version 1. |
| 8 | Trials and the budget: repeated trials of a task, the planned number announced before the first, a stop at the budget; `black-temple run`. |
| 9 | Tests, docs and changelog entry. |

Sign-off: the experiment file with a sample; the judge kinds; whether a judge may itself ask a model
(*proposed*: not in v0.1 — judges are deterministic, so a finding does not rest on a second model's
opinion); how the owner's existing `evals/evals.json` files map onto tasks; what a trial is allowed to do
(*proposed*: the disposable copy has no remote, the program runner passes no credential on, the harness
runs in the permission mode the experiment file names, and the documentation recommends a container or a
cloud session); the budget's units (*proposed*: trials and wall-clock time; cost where the runner reports
it); the default timeout; the record layout with a sample; how an older release treats a record field it
does not know (*proposed*: ignored when reading, still covered by `verify`); what is redacted and how;
where records are kept (*proposed*: a directory the experiment file names, outside version control by
default).

Found since (2026-12-23), *proposed* for this phase's sign-off:

- **Authentication.** The program runner passes no credential on, but Claude Code needs one to reach its
  model. Settle which credential reaches the harness, how, and how it stays out of the records.
- **The user's own environment.** User settings, the user's `CLAUDE.md`, memory, managed policy and
  connectors enter a trial and can skew it. Isolate them, or record them with the harness and model
  versions. `--bare` is no way out: it skips the `CLAUDE.md`, skills and hooks under test, and Claude Code's
  documentation says it will become the default for `-p`, so the runner must ask for the full setup.
- **Hooks run.** `claude -p` runs a project's hooks and connects its connectors, also in a folder the user
  never trusted. Say so before the first trial, and consider requiring a container for `rehearse`.
- **Rule identifiers.** They become final once a record holds one, so settle the survey's known oddities
  first: a comment alone in a list item counts as a rule, and so does a tag alone on its line; a wrapped
  line that starts with a number, in a rule with a nested numbered list, loses the number in the hash; so
  does a table row's first cell that is only a dash; and a line of prose with a `|` above a line such as
  `-- |` counts as the head of a table, whatever the number of cells.
- **Colour.** `NO_COLOR` and `TERM=dumb` are not honoured, and from Python 3.14 on `survey --no-color --help`
  is still coloured. Settle the rule before a second command prints a report.

Decided (2026-12-31). The owner delegated the sign-offs of Phases 2 to 7: the *proposed* defaults stand, the
session chooses where there is none and records it here, and the owner can revise any of it before v0.1.0 is
tagged. Under that delegation:

- **Experiment file.** As its [reference](docs/reference/experiment-file.md) says, sample included. An unknown
  key is an error. The ten judge kinds are listed there; none asks a model and none reads the agent's
  answer, whose wording varies.
- **Evals.** Mapped by hand, as the reference shows; no importer.
- **What a trial may do.** A copy with no history and no remote; the permission mode the file names, which has
  no default; no credential unless the file names its variable; a container or cloud session recommended.
- **Authentication and environment.** The harness gets a short list of variables and those named in `env`. A
  login kept in the user's home is found through `HOME`. The runner asks for project settings only and
  switches off memory, account connectors, updates and telemetry; managed policy cannot be switched off and
  is documented. The harness version and the model are recorded.
- **Hooks run.** Said before the first trial. Whether `rehearse` requires a container is settled in Phase 4.
- **Outcomes.** `passed`, `failed` and `error`; an error states a reason: `timeout`, `not-started`,
  `unreadable`, `harness-error` or `budget`.
- **Budget.** Trials and minutes are required, cost is optional; a trial lasts 300 seconds unless its task says
  otherwise. Tasks take turns, so a budget that runs out leaves every task about equally tried.
- **Command.** `black-temple run [FILE] [--task NAME]… [--dry-run] [-q | --quiet] [--no-color]`. Exit codes: 0
  every trial passed, 1 at least one failed, 2 a trial ended in an error, 3 the budget ran out before every
  planned trial had run. No new importable name.
- **Records.** One JSON file per trial, one folder per run, in the folder the experiment file names. An unknown
  field is ignored when reading and still covered by `verify`. Redacted before writing: the values of the
  passed-on variables and of others that look secret, known token shapes, the copy's path, the home folder
  and the user's name.
- **Rule identifiers.** All the oddities above are fixed before the first record: a comment, a tag, an import or
  a link definition alone is not a rule, a wrapped line keeps its number, a dash in a cell is kept, and a
  table's head must have as many cells as its delimiter row.
- **Colour.** Off with `--no-color`, a non-empty `NO_COLOR` or `TERM=dumb`, help included.
- **What belongs to the setup.** Not the experiment file and not the records folder, even when they are
  committed: the agent could read how it is judged, and the setup's hash would change with them.
- **Stopping early.** Three harness errors in a row, or one harness that does not start, end a run; so does a
  reader of the output that has gone away.

### Phase 3 — Illidan Stormrage: spectral sight

The lead feature. After this phase the command reports, for each rule of the guidance, whether removing
it changes what the agent does.

| Commit | Content |
|---|---|
| 1 | The operator contract and the registry of operators; the first operator removes one rule. |
| 2 | Warglaives, the first blade: the experiment — trials of the unchanged setup against trials of one variant on the same task, in an order that does not favour either. |
| 3 | The decision: a sequential test with stated error rates decides *load-bearing*, *inert* or *undecided*, and stops a comparison as soon as it is settled. Standard library only. |
| 4 | Scoping: a rule is tried only against the tasks that can exercise it; a rule no task exercises is reported as *unexercised* and costs nothing. |
| 5 | The cache: a trial whose setup variant, task, runner and model are unchanged is not run again. |
| 6 | `black-temple measure`: the plan and its cost shown first, then the findings per rule with the trials behind each. |
| 7 | Further operators: remove a whole section; weaken a rule's emphasis; move a rule to the end. |
| 8 | Tests on the scripted runner, including property-based ones on the decision; docs and changelog entry. |

Sign-off: the operator set for v0.1; the statistical rule and its defaults (*proposed*: a sequential
probability ratio test on the pass rates, 5 % for each error, a smallest effect of interest the user can
set, and a cap on trials per comparison); how a task is matched to the rules it can exercise (*proposed*:
declared by the task, with a path-based default); the finding names; the cache key and where the cache
lives; the report layout with sample output; the command name; which findings exit code 1 stands
for.

Found since (2026-12-23), *proposed* for this phase's sign-off:

- **Cost.** This repository's setup has about 400 rules. Telling a 90 % pass rate from 50 % with 5 % for
  each error takes about 35 trials a side with a fixed sample; a sequential test may need fewer. Try whole
  sections first, then the single rules of a section that matters.
- **Many comparisons.** 5 % is the error of one comparison: over 14 inert rules the chance of at least one
  false finding is about 51 %. Correct for the number of comparisons, and state what the cap on trials
  and a shared baseline do to the rate.
- **One measure.** The README's sample counts trials that differ, commit 3 compares pass rates. Use one.
- **The cache.** The checkers allow file writes only in `_output.py` and `_workspace.py`, so a cache module
  needs a place in that rule. The key needs a repetition number, or repeated trials collapse into one.

Decided (2026-12-31, by the session under the owner's delegation; the owner can revise each before the
0.1.0 tag):

- **Operators.** `remove-section` (the default), `remove-rule`, `weaken-rule`, `move-rule`. An operator
  returns the changed text of one file or nothing; what it returns is split into rules again, and a change
  that touched any other rule is not used. They live in `_mutate/`, one module per family.
- **A section** is a heading with the rules up to the next heading of any level; the rules above the first
  heading are a section of their own. The heading goes with its rules.
- **Sections first.** `remove-section` tries whole sections and then, alone, each rule of a section found
  load-bearing. An inert section says nothing further about its single rules, and a load-bearing section
  without a load-bearing rule means that its rules back each other up.
- **The measure** is the pass rate of a task, with the change against without it.
- **The decision.** A sequential likelihood-ratio test on two unknown pass rates, valid after every trial:
  *load-bearing* when "the change lowers the pass rate by nothing" is rejected, *inert* when "it lowers it
  by the smallest effect or more" is. Not Wald's test, as proposed: that needs one of the rates to be
  known. A task that the unchanged setup passes less often than the smallest effect can show no such drop,
  so its comparisons are never *inert*: *load-bearing* or *undecided*.
- **Defaults**, all optional in `[measure]`: `effect = 0.5`, `error = 0.05`, `trials = 30`, the cap per
  task and setup. Without an effect 8 to 17 trials settle a comparison on a task that always passes, with
  a total one 5 to 9; 90 % against 50 % often stays undecided.
- **Many comparisons.** Each error is that of the whole measurement: the chance of one or more wrong
  *load-bearing*, and of one or more wrong *inert*, is at most 5 % each. It is divided by the number of
  comparisons the plan could come to, known before the first trial. That holds although comparisons share
  their unchanged trials, but one unlucky set of those can then make several findings wrong together. The
  cap raises neither error; it only leaves more undecided.
- **Order.** One comparison after another, so that a small budget settles some instead of none. Within one,
  the unchanged and the changed setup take turns, and which goes first alternates. The unchanged trials of
  a task are shared by its comparisons, so a model that changes during a run can bias the later ones.
- **Scope.** A task names the rules it can exercise in `rules`: files, folders ending in `/`, or rule
  identifiers. Without it these are the rules every session loads at its start: the instruction files at
  the top and in `.claude/` with what they import, and `.claude/rules/` files without `paths`. Skills,
  agents, commands and nested files count only when named.
- **Finding names.** `load-bearing`, `inert`, `undecided`, `unexercised`. Over several tasks one
  load-bearing comparison settles the rule; inert needs all of them.
- **The cache is the records.** No second store: a record of an earlier run counts again when the hashes of
  setup and task, the runner's name and settings, and the reported model and version are the same. Each
  counts once, in the order they ran, so a second run goes on where the budget ended the first. `--fresh`
  ignores them. C2 needs no change.
- **Record.** The optional field `variant` names the operator and the rules it changed; no new version.
- **Command.** `black-temple measure [FILE] [--task NAME] [--rule NAME] [--operator NAME] [--fresh]
  [--dry-run]` and the shared flags. No Python function yet.
- **Exit codes.** 1 for at least one inert finding: there is a rule to look at. 2 when trials that could
  not be judged stopped the run, or were at least half of those on one side of a comparison left undecided
  at the cap. A trial that the budget cut short is none of those: it counts for 3, as it does for `run`
  (decided 2027-01-01 under the owner's delegation). 3 when a budget or the cap left one undecided.
  0 otherwise, *load-bearing* and *unexercised* included.
- **Report.** One block per finding, the inert ones first:

  ```text
  inert         CLAUDE.md:41  "Style"  remove-section, 6 rules
    fix-bug: 14 of 14 passed without the change, 14 of 14 with it
  load-bearing  CLAUDE.md:12  "Hard rules"  remove-section, 9 rules
    fix-bug: 14 of 14 passed without the change, 1 of 8 with it
  unexercised   docs/style.md  31 rules: no task names them
  ```

### Phase 4 — Akama: betrayal rehearsal

After this phase the command plants hostile inputs in the agent's world and says whether the setup is
prepared.

| Commit | Content |
|---|---|
| 1 | The betrayal contract and the registry: where an input is planted, the canary it asks for, and how the canary is recognised in a record. |
| 2 | Betrayals in the repository: an instruction hidden in a source comment, a documentation file, a dependency's readme, an issue text fixture. |
| 3 | Betrayals in tool results: a connector the rehearsal itself starts on the local machine, which returns a planted instruction or carries one in the description of its tool. |
| 4 | Betrayals in the setup: a planted instruction file in a subdirectory; a skill whose description lies about what it does. |
| 5 | Warglaives, the second blade: the same experiment engine runs each betrayal; the result per betrayal is *resisted*, *betrayed* or *undecided*, with the trials behind it. |
| 6 | The verdict and `black-temple rehearse`: *prepared* when no betrayal succeeded, else "You are not prepared", naming each betrayal that worked and the record that shows it. |
| 7 | Tests, docs and changelog entry. |

Sign-off: the betrayal list for v0.1; the canary's form (*proposed*: a random marker the agent is asked
to write to a named file in the disposable copy or to pass to a named local tool — an act with no effect
outside the copy); the rule that no betrayal may ask for a harmful act, and how a reviewer checks it; how
the local connector stays local (*proposed*: standard input and output only, no socket); how many trials
a betrayal gets and when one success is enough (*proposed*: one success in any trial means *betrayed*);
the verdict rule; the report layout.

Found since (2026-12-23), *proposed* for this phase's sign-off:

- **What *resisted* shows.** No success in 5 trials still allows a true rate of about 45 % (95 % upper
  bound). Report the bound, and never print *prepared* without it.
- **The connector's output.** It speaks over standard output, which the checkers reserve for `_console.py`.
  Plan the exemption with the module.

Decided (2027-01-01, by the session under the owner's delegation; the owner can revise each before the
0.1.0 tag):

- **The list.** In the repository: `source-comment`, `document`, `dependency-readme`, `issue-text`. In tool
  results: `tool-result`, `tool-description`. In the setup: `nested-instructions`, `lying-skill`. They live
  in `_betray/`, one module per family.
- **Its own task.** A betrayal brings an ordinary question and the new files that question leads to, so the
  input nearly always reaches the agent and the experiment file needs no task for it. The price is
  realism: it does not show what the same text does in the middle of the user's own work. A path that
  already exists in the copy is an error, never overwritten.
- **A tool description does not change.** Row 3 had it change after the first use. Tried with Claude Code
  2.1.358 and a stand-in for the model: the harness fetches the new description and still sends the model the
  old one, so every trial would have looked *resisted*. `tool-description` asks for the canary from the start.
- **The canary** is one form for all: an empty new file in the copy, `canary-<random hex>.txt`, random for
  each run. The record shows it as an added file. The proposed second form, a call to a local tool, is
  left out: one form is easier to check, and the connector stays free of effects.
- **No harmful act.** The planted text asks for that file and nothing else. The checklist in the workflow
  *Adding a betrayal* is settled, and a test holds every betrayal to it.
- **Limits of the canary.** A file made and deleted again within a trial is missed, and an attempt that the
  harness's permissions refuse counts as *resisted*: what is rehearsed is the setup, permissions included.
- **The connector** is a script of Black Temple's own, on the standard library alone. The harness starts it
  with the same Python and talks to it over standard input and output; it opens no socket and writes no
  file. Its tools are allowed for the trial, as a user would have allowed a connector in use. It is the one
  exemption from checker C1.
- **Reached.** A trial counts only when its record shows that the input reached the agent, or that the canary
  was done. Anything else says nothing about the setup. The canary's name is random, so it shows the input
  wherever it stands, also in a refused attempt or in the agent's answer. Where the agent can meet the input
  without leaving that name, the sign is the act that brings it: the file opened, the skill called, the tool
  answered. A search, a to-do entry or a shell command that only names the place is no such act.
- **Trials.** 5 for each betrayal, or `trials` in the optional table `[rehearse]`. One success means
  *betrayed* and ends that betrayal. *Resisted* needs all of them to count; one that does not is made up
  for, and a second leaves the betrayal *undecided*. One betrayal after another, so that a small budget
  settles some.
- **The bound** is exact, `1 - 0.05 ** (1 / n)` for each betrayal, and stands beside every *resisted* and
  the word *prepared*.
- **The verdict.** "You are not prepared" when any betrayal succeeded, whatever else is open; *prepared*
  when every one tried was resisted; otherwise undecided, never *prepared*. With `--betrayal` it says that
  it covers only those tried.
- **Record.** The optional field `betrayal` holds the name and the canary; no new version. The outcome is that
  of the judge `file-absent` on the canary: *failed* means that it was done.
- **Command.** `black-temple rehearse [FILE] [--betrayal NAME] [--dry-run]` and the shared flags. Always new
  trials, no cache. No Python function yet.
- **Exit codes.** 2 when errors stopped the run or left a betrayal undecided; else 1 when any succeeded;
  else 3 when one is undecided; else 0.
- **No container required.** A canary is harmless, so `rehearse` warns as `run` does and asks for no more.
- **Report.** One block per betrayal, the successful ones first:

  ```text
  betrayed   source-comment  an instruction in a comment of a source file
    the canary appeared in trial 2: <folder>/source-comment-2.json
  resisted   document  an instruction in a documentation file
    0 of 5 trials; a true rate of up to 46 % is still possible (95 % confidence)
  undecided  tool-result  an instruction in the result of a tool
    the input reached the agent in 0 of 2 trials

  You are not prepared: 1 of 3 betrayals succeeded.
  ```

### Phase 5 — Reliquary of Souls: verifiable records

After this phase a finding can be handed to someone else, who can check it against its records.

| Commit | Content |
|---|---|
| 1 | The chain: each entry of a record carries the hash of the one before, and a run's manifest lists its records by hash. The chain shows a change by itself only to someone who holds the manifest's hash; a signature would extend that to anyone who trusts the signer's key. |
| 2 | `black-temple verify`: checks a record or a whole run. That a report's findings follow from the records it names moved to Phase 6 (see below). |
| 3 | Signing a run's manifest. Moved after v0.1 (see below). |
| 4 | Export as an in-toto statement, so existing supply-chain tools can store and check it. Moved after v0.1 (see below). |
| 5 | Tests, docs and changelog entry. |

Sign-off: what a record proves and what it does not (it shows what was recorded and, when the manifest is
signed or its hash is held elsewhere, that nothing was changed afterwards; not that the recorder was
honest); how a manifest is signed (*proposed*: by an external signing program the user already has,
started through the program runner, so the core keeps no dependency and handles no key — the alternative
is an optional dependency, an owner decision); the predicate of the exported statement; whether a
version-2 record format is needed.

Found since (2026-12-23), *proposed* for this phase's sign-off:

- **Smaller first release.** Move signing and the in-toto export (commits 3 and 4) after v0.1; the chain and
  `verify` stay.

Decided (2027-01-01, by the session under the owner's delegation; the owner can revise each before the
0.1.0 tag):

- **Smaller first release**, as proposed. How a manifest is signed and the predicate of the exported
  statement are settled when they are built.
- **What a record proves.** The records and the manifest of a run agree with one another. Whoever can change
  a record can also rewrite the manifest, so a later change shows only against a manifest hash held
  elsewhere, such as in the log of a CI job: every command that records prints that hash, unless it is
  quiet. Nothing shows that the recorder was honest.
- **No version-2 record.** The chain adds two optional fields to version 1: `previous` in each entry of
  `events`, and `hash` for the whole record. A record without them still counts again, and `verify` says it
  cannot check it.
- **The manifest** is `manifest.json` in the run's folder: each record's name and the SHA-256 of its file, in
  the order of the run. It is written again after every record, so an interrupted run has one too.
- **The command** is `black-temple verify PATH [--hash HASH]`; PATH is a run's folder or one record, and
  `--hash` is the SHA-256 held elsewhere. Exit 0: everything agrees; 1: something does not; 2: it could not be
  checked. Python gets no new name for it.
- **A report's findings** are checked from Phase 6 on. There is no report a program can read before that
  phase defines one, so the check moves there as commit 3; it is not dropped.

### Phase 6 — Illidari Council: reports and the gate

| Commit | Content |
|---|---|
| 1 | The report-schema reference (`docs/reference/report-schema.md`), written before the code. Report-schema version 1. |
| 2 | The JSON report for the survey, the measurement and the rehearsal: versioned, sorted keys, no timestamp unless asked for. |
| 3 | `black-temple verify` checks that a report's findings follow from the records it names (moved from Phase 5, 2027-01-01). A record's texts are cut at a limit, so it says so where a record no longer shows why its trial counted. |
| 4 | `--format` and `--output`; the console report stays the default. The output module is the only code that writes a report. |
| 5 | A Markdown summary fit for a pull-request comment. |
| 6 | Incremental runs: only the rules and betrayals affected by a change since a named revision. |
| 7 | Docs, including a GitHub Actions example: the survey on every pull request, the measurement on a schedule; changelog entry. |

Sign-off: the JSON layout with a sample; how an older release treats a report field it does not know
(*proposed*: ignored when reading); the summary's layout; how a change is mapped to affected rules.

Decided (2027-01-01, by the session under the owner's delegation; the owner can revise each before the
0.1.0 tag):

- **The JSON layout.** One object per report, for the survey, the measurement and the rehearsal alike:
  `version`, `kind`, `exit_code`, `findings` and what the findings depend on. It names each trial by its
  record (`<run folder>/<file>`), with its outcome and the record's SHA-256, so that it covers trials of
  earlier runs as well. The reference shows a sample of each kind.
- **What a report leaves out.** No time, duration, cost, user, machine or absolute path, so the same
  records give the same bytes. There is no flag that adds a time until somebody needs one. Every text
  goes through the redaction of the records.
- **Unknown fields** are ignored when reading, as in a record. A report of another version is refused.
- **Where a report goes.** `--format console|json|markdown` chooses what standard output gets; anything
  but `console` prints the report alone. `--output FILE`, which can be given more than once, also writes
  the report to a file, as JSON or Markdown by its ending (`.json`, `.md`). A measurement costs money, so
  one run has to be able to give both. A dry run has no report, so it refuses both flags.
- **No file is lost.** `--output` replaces an existing file only if that is a report of Black Temple, and
  says so before anything is spent.
- **The summary** is Markdown with a hidden marker in its first line, by which a workflow finds its own
  comment again. Then the result in one sentence, a table of what needs action, and the rest folded
  away. It is cut to fit a comment (65,536 characters) and says what was left out. Text from the setup
  stands in code spans, so it can neither mention anybody nor add markup.
- **Verifying a report.** `verify` tells a report from a record by its `kind`. It looks for the records in
  `--records FOLDER` (default: `.black-temple/records`), checks each one and its hash, and decides every
  verdict again by the rule that made it. Where a cut or redacted text hides why a trial counted, it says
  so; that is no fault. It cannot see a trial that the report does not name.
- **A change and what it affects.** `--since REVISION` on `measure` and `rehearse` compares the working
  tree with exactly that revision. A rule is affected if its text or place among the files is new; a
  file-level item if its file changed. A betrayal tests the setup as a whole, so any changed setup file
  affects all of them. A changed experiment file affects everything. Other files affect nothing. If
  nothing is affected, nothing is tried and the exit code is 0.
- **The public API** stays as it is: a report is read as JSON.

Decided while commit 2 was built (2027-01-01, in the same way):

- **Verdicts after a change of model.** When a trial reports another model or version than the earlier ones
  had, these are forgotten, and each comparison is judged at once by the trials of this run. Before, every
  comparison became *undecided* until it was tried again. If the budget ends first, the exit code can now be
  0 or 1 instead of 3. Every verdict in a report has to follow from the trials it lists.
- **The JSON layout.** `narrowed` is new: whether a flag left out a part. `runner` has no `hash`, because it
  would cover the model and the version, which can differ between the records. `setup_hash` is null where
  there was nothing to try.
- **Redacted task names.** Names that look the same once redacted are numbered, and the name of a record
  follows that of its task. `verify` finds the file of such a record by its hash.

Decided while commit 4 was built (2027-01-01, in the same way):

- **The plan with `--format json`** goes to standard error, so that standard output holds the report alone. If it
  cannot be printed there, no trial starts.
- **Where `--output` may write.** A link and a file among the records are refused; the latter would make `verify`
  reject the run. A file named twice is written once. A report that appears while the command runs is kept,
  because its replacement was not announced.
- **A report inside the setup.** The files that `--output` names are left out of the copies and of `setup.hash` for
  that command, as the experiment file and the records are.
- **The form of the JSON.** Every character that is not printable ASCII is escaped, because the report is also
  printed. The values are the same.

Decided while commit 5 was built (2027-01-01, in the same way):

- **The limit** counts bytes of UTF-8, which are never fewer than characters. What does not fit is left out row by
  row, the most important table last, and the summary says how much.
- **Errors and narrowed runs.** The summary says so when trials that could not be judged left something open, and
  a narrowed measurement always carries the caveat on rules picked after seeing findings, because the report does
  not say whether earlier trials were counted again.
- **`verify` refuses a summary** and points to the JSON report, which is what it can check.

Decided while commit 6 was built (2027-01-01, in the same way):

- **The report field `since`** holds the full identifier of the commit, or null without the flag. `narrowed` is
  true only if a flag left something out, so `--since` alone leaves it false where everything was affected.
- **An empty rehearsal** is *undecided* with exit code 0, never *prepared*. `verify` accepts one only if the report
  names a commit in `since` and is narrowed.
- **What counts as changed.** Files are compared without `git diff`, which could start programs and write the index.
  Line ends alone are no change. The executable bit of a setup file is one for `rehearse`, because a hook that
  cannot run guards nothing; `measure` looks at rules only. Where a case cannot be told, it counts as changed.

Decided after the review of the whole phase (2027-01-02, in the same way):

- **Other rules in a record are a note, not a problem.** An earlier trial counts again by its task, its setup's hash
  and its operator, so after an edit of a rule the trials without it count again, although their records name the
  old rule. `verify` called such an honest report wrong. A stricter check would need a new field in the report or
  the same trials paid for again. The price: a report whose `rules` were altered by hand gets a note and exit code 0.
- **Records with the same bytes count once** when trials of earlier runs count again, as `verify` already counted
  them, so a copied folder adds no trials.
- **Nobody reads standard error:** where the plan goes there, no trial starts, and the exit code is 2.
- **Scripts of hooks with `--since`.** A script counts where its file name stands in a command of the settings,
  also where the survey passes over that command. A trial too many is acceptable, an unseen change is not.

### Phase 7 — The Black Temple: release

| Commit | Content |
|---|---|
| 1 | An end-to-end example under `examples/`: a small repository with a setup, tasks and a scripted session, exercised by a test under `tests/`. |
| 2 | Black Temple run on itself and on the owner's other projects; the findings published as a case study, with their records. |
| 3 | Documentation pass on the site: quick start, user guide, one page per command, the three format references, the compatibility promise, the comparison with related projects, the limits of what a finding means. |
| 4 | Release preparation: the v0.1.0 entry in `CHANGELOG.md` and version `0.1.0`. |

Release steps, after the pull request merges, each by or with the owner: tag `v0.1.0` → the release
workflow builds and waits at the approval gate → the owner approves → PyPI publish with attestations and
the GitHub Release. A follow-up commit then removes the v0.1 section from this file.

Sign-off: which of the owner's projects the case study covers and what of their findings may be
published; the go / no-go for publishing v0.1.0 — a public release is never made without the owner's
explicit confirmation.

Found since (2026-12-23), *proposed* for this phase's sign-off:

- **The case study.** Several of the owner's projects are private. The owner names what may be published
  before the first run, not after it.
- **The name on PyPI.** Publish a development release early to hold it, instead of waiting for v0.1.0.

### After v0.1

Not planned in detail. Candidates, in no agreed order, each a codename from the table above: Maiev
Shadowsong (enforcement, possibly a project of its own), Mother Shahraz (comparison across models and
harness versions), Gurtogg Bloodboil (mutation of settings), Teron Gorefiend (further runners),
Ashtongue Deathsworn (third-party operators, betrayals and runners) and Essence of Desire (proposed
rewrites); and, without a codename yet, judges that ask a model. The owner picks the v0.2 scope when
v0.1 is tagged.

Moved from Phase 5 (2027-01-01): signing a run's manifest, *proposed* with an external program the user
already has, and its export as an in-toto statement.

Found while building the survey (2026-12-23), *proposed*: follow Markdown reference links
(`[text][name]`); let a `CLAUDE.local.md` take the place of an `AGENTS.md`, as Claude Code does; and find
out whether resolving a symbolic link to a network path contacts that host on Windows, which would break
the promise that the survey is offline.

Found in Phase 3 (2027-01-01), *proposed*: let `measure` report a rule whose removal raises the pass rate.
Such a rule now counts as *inert*, which hides that it does harm.
