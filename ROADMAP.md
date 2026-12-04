# Project Black Temple — Roadmap

The planned scope of the next release. `CHANGELOG.md` records what shipped; this file records what is
planned. A release's section leaves this file when the release is tagged. Owner decisions are dated.

Two marks show how firm a value is:

- *proposed* — a default set by the planning session of 2026-12-04, to which the owner delegated the
  scope. The owner has not confirmed it yet. A phase shows its *proposed* items at sign-off and waits; it
  never treats one as decided.
- *inherited* — a value the owner already confirmed for Project Icecrown (its Phase 0 sign-off of
  2026-11-26 and the guidance alignment of 2026-12-03) and that this project takes over unchanged, because
  the owner asked for the same process (2026-12-04). The owner may still change it here.

## What Project Black Temple is

An open-source (MIT) Python toolkit for **preflight readiness checks as code**: declare what a job needs
before it runs, and get one verdict — prepared, or not prepared and why.

The problem it solves: a job fails forty minutes in because a variable was never set, a tool is two major
versions behind, the disk is full or a host does not answer. Each of those was knowable before the job
started. Teams learn them one failure at a time and write them down in a README, a wiki page or a shell
script nobody tests. Black Temple turns that list into a small file kept next to the code:

1. **Declare** the requirements in a plan (`black-temple.toml`): tools and their versions, settings,
   files and directories, free space, endpoints.
2. **Check** them in one run, before the job: every check is read-only and bounded by a timeout.
3. **Read** one verdict. Every unmet requirement is listed at once, with what was found and what was
   expected, instead of one failure per attempt.
4. **Gate** on it: an exit code for a pipeline, an exception for a Python job, a JSON report for a tool.

Audience: engineers who run pipelines, scheduled jobs, deployments or onboarding scripts and want the
"is this machine ready?" question answered in seconds, the same way on a laptop, a CI runner and a server.
Form: a Python library and a `black-temple` command. No server, no account, no agent to install.

What sets it apart (*proposed*, to be confirmed by a written comparison with the existing tools at the
Phase 1 sign-off — server-validation tools such as goss and testinfra, assertion steps in automation
tools, cluster preflight tools, and the per-tool `doctor` commands): a check observes and never changes
anything; a secret is checked without ever being shown; the core has no runtime dependency, so the tool
that checks an environment does not first have to be made to fit it; and the same plan serves the command
line, a Python guard at the top of a job, and a machine-readable report.

### Codenames

Each system is named after the Black Temple and the encounters inside it; the assignment below is
*proposed*. An entry point shows a codename
in a banner on an interactive terminal only; logs, CI output and `--quiet` runs stay plain, and no public
identifier (command, flag, plan key, API name, report field) uses one (*inherited*).

| Codename | System | In v0.1 |
|---|---|---|
| **Illidan Stormrage** | **The lead feature.** The verdict: the engine that runs a plan and decides *prepared* or *not prepared* — "You are not prepared!" | Phase 1 |
| **Temple of Karabor** | The foundation the temple was built on: packaging, the guidance machinery, the checkers, CI and the release pipeline | Phase 0 |
| **High Warlord Naj'entus** | The check contract and the registry of check kinds: the first encounter, which every check passes | Phase 1 |
| **Akama** | The plan: `black-temple.toml`, its loading and validation — the one who opens the gate | Phase 1 |
| **Shade of Akama** | Environment checks: a variable is set, or matches a pattern, and its value is never shown | Phase 1 |
| **Warglaives of Azzinoth** | The twin blades: the `black-temple` command with its console report (Phase 2) and the JSON report (Phase 5) | Phases 2, 5 |
| **Maiev Shadowsong** | The warden: timeouts, the one program runner, bounded parallel execution, redaction — every check stays contained | Phase 3 |
| **Mother Shahraz** | Gear checks, after the raid's own gear check: the Python version, installed packages, programs on the path and their versions | Phase 4 |
| **Supremus** | Ground checks: files and directories, permissions, free disk space | Phase 4 |
| **Illidari Council** | Network checks: a name resolves, a port answers, a certificate is not about to expire, a URL returns the expected status | Phase 6 |
| Reliquary of Souls | Database checks in three essences: it connects, the schema is there, the data is there | later |
| Teron Gorefiend | Freshness: the age of a file or of data — dead things that still walk | later |
| Gurtogg Bloodboil | Pressure: memory, CPU count, load | later |
| Ashtongue Deathsworn | Allies from outside: a plugin interface for third-party check kinds | later |
| Essence of Desire | Remediation hints: what to run to become prepared. Black Temple still changes nothing itself | later |

Project Black Temple is an independent open source project, named after the legendary raid as an homage.
It is not affiliated with or endorsed by Blizzard Entertainment, and it has nothing to do with World of
Warcraft. It uses no Blizzard artwork, logo, font or text.

## v0.1 — You are not prepared

Goal: a pip-installable first release in which a user can declare a job's requirements in one file, check
them from the command line or from Python, read one clear verdict, and gate a pipeline on it.

### Scope rules

Owner decisions (2026-12-04):

- **Licence.** MIT, open source, in a public repository.
- **Naming.** The project is inspired by the Black Temple raid.
- **Process.** Development follows the process of the owner's other projects, as aligned on 2026-12-03:
  a roadmap with dated decisions, an operating contract, a routing skill, writer / reader / reviewer
  agents, mechanical checkers, one verify command, GitHub workflows, a dedicated cloud environment, and
  phase-based delivery with sign-off.
- **Scope.** Delegated to the planning session ("a blank canvas"); everything below marked *proposed* is
  that session's choice and waits for the owner.

*Proposed* (planning session, 2026-12-04):

- **A check observes; it never changes.** No check writes, deletes, moves, installs or repairs. The only
  file Black Temple writes is a report the user asked for. "Is this directory writable?" is answered from
  permissions, never by writing a probe file.
- **Every check ends.** Each has a timeout; a check that cannot be evaluated is reported as an error, never
  as a pass and never as a hang.
- **No network unless the plan declares it.** Only a network check opens a connection, and only to the
  host its plan entry names. No telemetry, no update check, no download. Tests are offline.
- **Secrets are never shown.** The value of an environment variable, the content of a file and the
  credentials in a URL never appear in a result, a report, a log or an error message.
- **No runtime dependency.** The core installs with the standard library alone. A dependency, also an
  optional one, is an owner decision.
- **One plan, every surface.** The command, the Python API and the reports are views of one engine.
- **Deterministic reports.** The same results give the same report, byte for byte; durations and
  timestamps appear only on request.
- **Two format versions.** The plan-format version (what a `black-temple.toml` may hold) and the
  report-schema version (the JSON report) are separate, each written from the first commit that needs
  it. A newer release reads every earlier plan format, or refuses it with a clear error.
- **Platforms.** A check kind that cannot work on a platform says so in its result.
- **Not in v0.1.** The *later* codenames above; checks against a remote machine (SSH, containers,
  clusters); scheduling or a daemon; a web UI.
- **Delivery.** One pull request per phase, several commits each; phases 0 to 7 in the order listed.
- **Sign-off.** Each phase lists what the owner confirms before its code is written.

*Inherited* from Project Icecrown:

- **Support policy.** Every CPython version that is not end-of-life, from 3.11 (today 3.11–3.15), on
  Linux, macOS and Windows.
- **Typed.** The package ships `py.typed` and passes a strict type check that gates every pull request.
- **Compatibility promise.** What is public, what 0.x may break and how a deprecation is announced is
  written down in Phase 0 and published with the release. Its content in `docs/compatibility.md`
  restates the *proposed* scope rules and is confirmed with them.

### Status

| Phase | Status | Pull request |
|---|---|---|
| 0 — Temple of Karabor: foundation and guidance | Built on the first development branch; waiting for the owner's review | |
| 1 — Illidan Stormrage: the verdict | Not started | |
| 2 — Warglaives of Azzinoth: the command | Not started | |
| 3 — Maiev Shadowsong: containment | Not started | |
| 4 — Mother Shahraz and Supremus: gear and ground checks | Not started | |
| 5 — The second glaive: the JSON report and the Python guard | Not started | |
| 6 — Illidari Council: network checks | Not started | |
| 7 — The Black Temple: release | Not started | |

### Running a phase

One development session per phase, in order. A phase starts only when the previous phase's pull request
is merged. Kick-off prompt: "Implement Phase N of `ROADMAP.md` following its Running a phase section."

1. **Read.** This file, then `CLAUDE.md` and the skill; route each commit through the skill's workflow
   file.
2. **Sign-off first.** Present the phase's sign-off items to the owner — the *proposed* defaults, the
   items with no default, and the concrete form of each (signatures, file layouts with sample content,
   sample output) — and wait for confirmation before writing code. Record each confirmed decision under
   the phase, dated, in the phase's first commit.
3. **Implement.** One commit per table row, in order, each passing the verify command.
4. **Review.** The `reviewer` agent reviews the whole phase diff before the pull request opens; its
   findings are fixed in further commits and reviewed again.
5. **Deliver.** One pull request for the phase; the phase's Status row names it ("In review"). The next
   phase's first commit sets the previous row to "Merged". Each phase adds its entry to the
   "Unreleased" section at the top of `CHANGELOG.md`; Phase 7 turns it into the release entry.
6. **Stay in scope.** The scope rules bind every phase. A phase that finds an agreed item infeasible, or
   needs something not listed here, stops and asks the owner; it never narrows or widens scope itself.
7. **Tests are offline.** No test touches the network.
8. **Each phase ships something usable.** The package builds, installs and passes its tests from the
   built wheel at the end of every phase.

### Phase 0 — Temple of Karabor: foundation and guidance

Builds the process and the pipeline every later phase runs under. No product feature. Built in the
planning session of 2026-12-04 from Project Icecrown's Phase 0, adapted to this project.

| Commit | Content |
|---|---|
| 1 | This roadmap and `README.md`. |
| 2 | Packaging and quality configuration: `pyproject.toml` (hatchling, SPDX licence expression, the single product version `0.1.0.dev0`, dependency groups, no runtime dependency), the `src/black_temple/` skeleton with `py.typed`, `uv.lock`, `.gitignore`, `.gitattributes`, `.editorconfig`; `ruff`, `mypy` strict, pytest with warnings as errors and sockets disabled, branch coverage at 90 %, Hypothesis, `.pre-commit-config.yaml`, `.gitleaks.toml`. |
| 3 | Guidance: the operating contract `CLAUDE.md` (at most 80 lines and 8 KiB); the routing skill `.claude/skills/black-temple-development/` with its references and workflows; the agents (`implementer`, `reader`, `reviewer`, `scribe`); the pointer-only path rules and command skills (`verify`, `review-diff`, `guidance-change`, `new-check`, `release`); `.claude/settings.json` and the hooks (`session-start.sh`, `post_edit_check.py`, `stop_check.py`); `evals/evals.json`. |
| 4 | Checkers under `tools/` with their tests under `tests/tools/`: `check_conventions.py`, `check_guidance_integrity.py`, `check_docs_sync.py`, `release_notes.py` and the one verify command, `verify.py`. |
| 5 | CI and supply chain: `ci-pre-commit`, `ci-docs-sync`, `ci-tests` (the support matrix, ending in one `CI gate` check), `ci-build`, `ci-docs`, CodeQL, dependency review, OpenSSF Scorecard, the tag-triggered `release` workflow with trusted publishing and attestations, `dependabot.yml`, `CODEOWNERS`, the rulesets under `.github/rulesets/`. |
| 6 | Documentation and community: the documentation site skeleton under `docs/` (home, user guide stub, the compatibility promise, placeholders for the plan format and the report schema), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, issue and pull-request templates, `CHANGELOG.md`, `tests/README.md`. |

*Inherited* (Project Icecrown, confirmed by the owner on 2026-11-26 unless dated otherwise):

- **Tools.** `hatchling`, `uv` with `uv.lock`, `ruff`, `mypy` strict, pre-commit, gitleaks, actionlint,
  `zizmor`, CodeQL, Hypothesis, `pytest-socket`; Sphinx with MyST-Parser, sphinx-autoapi and Furo for
  the documentation site; `CHANGELOG.md` in the Keep a Changelog layout; the `src/` layout; 90 % branch
  coverage.
- **CI matrix.** Tests on Python 3.11–3.15 on `ubuntu-24.04`; 3.11 and 3.15 on `macos-15` (arm64) and
  `windows-2025`; 3.15 on `ubuntu-24.04-arm`; a lowest-bound job on 3.11; pre-release dependencies and
  `3.16-dev` reported and non-blocking. Runner labels pinned, never `-latest`.
- **Models.** Session `opus` at effort `high`; `implementer` `opus` / `high`; `reviewer` `opus` /
  `xhigh`; `reader` `sonnet` / `medium`; `scribe` `haiku` / `low`. Aliases, not pinned model IDs.
- **Permissions.** Default mode `acceptEdits`. Allow: the verify and check commands, `uv run` of pytest,
  ruff, mypy and pre-commit, `uv sync`, read-only git. Ask: edits to the guidance machinery and CI
  files, `pyproject.toml`, the two format references; `uv add`, `uv remove`, `uv publish`, `git push`,
  `git tag`. Deny: reading `.env` files, keys and credential files; the built-in explore agent.
- **Hooks** (2026-12-03). A post-edit lint and a Stop hook that runs the fast gates once after a turn
  that edited a file; both fail open.
- **Rulesets.** `main`: pull request required with no required approval (one maintainer), the CI checks
  required, conversations resolved, no force-push or deletion. `v*` tags: created only by the owner,
  never moved or deleted.

*Proposed* for this project (planning session, 2026-12-04; the owner confirms them when reviewing Phase 0):

- **Names.** The project is **Project Black Temple**; the distribution and the command are
  `black-temple`, the import name is `black_temple`, and the plan file is `black-temple.toml`. The name
  `black-temple` was unregistered on PyPI on 2026-12-04; a name is held only once a release is published.
- **Hard rules R1–R9** and the **ask-first list**, as written in `CLAUDE.md` and in full in the skill's
  `conventions.md`.
- **Mechanical conventions.** C1 console output only through the message helpers; C2 a program is
  started only by the one runner module, and nothing but the one output module writes, creates, deletes
  or renames a file; C3 a network module is imported only by the network checks; C4 public modules are
  only `__init__`, `__main__` and declared entry points, whose functions stay short; C5 test files only
  under `tests/`; C6 format-version constants only in the versions registry; C7 `__all__` exists, is
  sorted, and every name in it has a docstring.
- **Cloud environment.** Development sessions run in `black-temple-dev`: limited network with the
  package registries allowed, and a setup script that installs a current `uv` and the locked
  development environment.

Owner steps that no session can take, each needed before the phase that uses it:

- Import the three rulesets in `.github/rulesets/` and turn on private vulnerability reporting,
  Dependabot alerts and code scanning (before Phase 1 merges).
- Create the `testpypi` and `pypi` environments and the pending trusted publishers, and rehearse the
  release workflow with `0.1.0.dev0` on TestPyPI (before Phase 7; Project Icecrown did this in Phase 0).
- Check the trademark registers for the project name before the first release; this file is not legal
  advice.

### Phase 1 — Illidan Stormrage: the verdict

The lead feature. After this phase the Python API can load a plan, run it and say whether the machine is
prepared.

| Commit | Content |
|---|---|
| 1 | The plan-format reference, written before the code (`docs/reference/plan-format.md`): the file's keys, the fields every check shares (kind, name, severity, tags), sample plans. Plan-format version 1. |
| 2 | The foundations every later module uses: the exception hierarchy rooted at `BlackTempleError`, the versions registry, the console message helpers. |
| 3 | Naj'entus: the check contract (what a check kind receives and returns) and the registry of kinds. A result holds the outcome (`passed`, `failed`, `skipped`, `error`), what was found and what was expected. |
| 4 | Akama: loading and validating a plan. Every problem in a plan is reported at once, with its place in the file; an unknown kind or key is an error, never ignored. |
| 5 | Shade of Akama: the first check kind, `env` — a variable is set, is not empty, or matches a pattern. The value never enters a result. |
| 6 | Illidan: the engine. It runs the checks in plan order, turns an exception inside a check into an `error` result, and derives the verdict. |
| 7 | Public API: `load_plan`, `check` returning a `Verdict`, the result types and the exception hierarchy. |
| 8 | Tests, including property-based ones: the verdict depends only on the results; a required failure always means *not prepared*; a planted secret never appears in any result. |
| 9 | Docs and changelog entry. |

Sign-off: the written comparison with existing tools; the plan format with a sample file (*proposed*:
TOML, one `[[check]]` table per requirement, `format = 1` at the top); the outcome set and the verdict
rule (*proposed*: *not prepared* when a `required` check failed or could not be evaluated; an `advisory`
check never changes the verdict); the severities (*proposed*: `required`, the default, and `advisory`);
the `env` check's fields; the public signatures; whether a plan may read values from the environment
(*proposed*: no interpolation in v0.1).

### Phase 2 — Warglaives of Azzinoth: the command

After this phase the command line can check a plan and gate a pipeline with its exit code.

| Commit | Content |
|---|---|
| 1 | The `black-temple` command: `check` (run the plan) and `list` (show the plan's checks without running any); shared flags; `--quiet`. |
| 2 | The console report: one line per check, then the verdict; failures first; bounded in length; colour and the banner on an interactive terminal only. |
| 3 | Selecting checks: by tag and by name. A selection that matches nothing is an error. |
| 4 | Exit codes, documented and tested. |
| 5 | Docs and changelog entry. |

Sign-off: the command and flag names; the CLI library (*proposed*: `argparse`, no dependency); where the
plan is looked for (*proposed*: `--plan`, else `black-temple.toml` in the working directory, with no
search of parent directories); the exit-code table (*proposed*: 0 prepared, 1 not prepared, 2 a usage or
plan error, 3 a required check could not be evaluated, so a pipeline can tell "not ready" from "could not
tell"); the console layout with sample output and its length bounds.

### Phase 3 — Maiev Shadowsong: containment

| Commit | Content |
|---|---|
| 1 | Timeouts: a default and a per-check `timeout` field (an optional field, so the plan-format version stays); a check that runs out of time is an `error` result naming the limit. |
| 2 | The program runner, the only code that starts a program: no shell, an argument list, a timeout, captured and capped output, a minimal environment. |
| 3 | Bounded parallel execution with results still reported in plan order. |
| 4 | Redaction as a last line of defence: values the engine knows to be secret are masked wherever a message is rendered. |
| 5 | Docs and changelog entry. |

Sign-off: the default timeout (*proposed*: 10 seconds); the parallelism default (*proposed*: sequential
unless `--jobs` is given); what the program runner passes on from the environment; what happens to a
program still running at its timeout (*proposed*: it is terminated, then killed).

### Phase 4 — Mother Shahraz and Supremus: gear and ground checks

| Commit | Content |
|---|---|
| 1 | `python`: the running interpreter satisfies a version requirement. |
| 2 | `package`: an installed distribution is present and satisfies a version requirement, read from the installed metadata, never by importing it. |
| 3 | `executable`: a program is on the path and, on request, reports a version that satisfies a requirement. |
| 4 | `path`: a file or directory exists, is of the stated kind, and is readable, writable or executable — answered from permissions, never by writing. |
| 5 | `disk`: free space at a path is at least a stated amount. |
| 6 | Docs and changelog entry. |

Sign-off: each kind's fields with samples; how a version requirement is written and compared (*proposed*:
PEP 440 specifiers through the `packaging` library — a first runtime dependency and therefore an owner
decision; the alternative is a small built-in comparison of dotted numeric versions); how a program is
asked for its version (*proposed*: a declared argument list, `--version` by default, and a declared
pattern to find the version in its output).

### Phase 5 — The second glaive: the JSON report and the Python guard

| Commit | Content |
|---|---|
| 1 | The report-schema reference (`docs/reference/report-schema.md`), written before the code. Report-schema version 1. |
| 2 | The JSON report: versioned, sorted keys, no timestamp or duration unless asked for. |
| 3 | `--format` and `--output` on `check`; the console report stays the default. The output module is the only code that writes a file. |
| 4 | The Python guard: `require(plan)` raises `NotPreparedError` carrying the verdict, for the first line of a job. |
| 5 | Docs, including a GitHub Actions example that gates a job on the verdict, and the changelog entry. |

Sign-off: the JSON layout with a sample; the guard's name and signature.

### Phase 6 — Illidari Council: network checks

The only phase whose code opens a connection, and only to a host a plan names.

| Commit | Content |
|---|---|
| 1 | `dns`: a name resolves. |
| 2 | `tcp`: a port accepts a connection within the timeout. |
| 3 | `tls`: a certificate is valid for the name and does not expire within a stated number of days. |
| 4 | `http`: a URL answers with an expected status. Credentials in a URL are refused, not masked. |
| 5 | Docs and changelog entry. |

Sign-off: each kind's fields; how the tests stay offline (*proposed*: against servers the test itself
starts on the loopback interface, which the test configuration would then allow for those tests
only); whether `http` follows
redirects (*proposed*: no) and may send headers (*proposed*: not in v0.1, since a header is where a secret
would go).

### Phase 7 — The Black Temple: release

| Commit | Content |
|---|---|
| 1 | An end-to-end example project under `examples/`, exercised by a test under `tests/`. |
| 2 | Documentation pass on the site: quick start, user guide, one page per check kind, the two format references, the compatibility promise, a comparison with related tools. |
| 3 | Release preparation: the v0.1.0 entry in `CHANGELOG.md`, version `0.1.0`, the Status row of this phase set to "In review". |

Release steps, after the pull request merges, each by or with the owner: tag `v0.1.0` → the release
workflow builds and waits at the approval gate → the owner approves → PyPI publish with attestations and
the GitHub Release. A follow-up commit then removes the v0.1 section from this file.

Sign-off: the go / no-go for publishing v0.1.0 — a public release is never made without the owner's
explicit confirmation.

### After v0.1

Not planned in detail. Candidates, in no agreed order, each a codename from the table above: Reliquary of
Souls (database checks), Teron Gorefiend (freshness), Gurtogg Bloodboil (resource pressure), Ashtongue
Deathsworn (third-party check kinds) and Essence of Desire (remediation hints); and, without a codename
yet, a pytest plugin. The
owner picks the v0.2 scope when v0.1 is tagged.
