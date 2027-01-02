# Changelog

All notable changes to Project Black Temple are recorded here, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project follows
[Semantic Versioning](https://semver.org/); what is covered is in the
[compatibility promise](docs/compatibility.md).

## [Unreleased]

### Added

- Phase 6, Illidari Council: `survey`, `measure` and `rehearse` give their result as a report for other programs, in
  the [report schema](docs/reference/report-schema.md), version 1. `--format json` prints it alone on standard
  output, and `--output FILE` also writes it to a `.json` file, which may replace only an older report. See the
  [user guide](docs/user-guide.md#save-a-report).
- `--format markdown`, or an `--output` file that ends in `.md`, gives the same result as a summary for people that
  fits a comment on a pull request: what needs action first, the rest folded. Text from the setup stands in it as
  code. See the [user guide](docs/user-guide.md#a-summary-for-a-pull-request).
- `black-temple verify` also checks a report: that each record it names is there and unchanged, that each trial is
  listed as its record has it, and that the verdicts and the exit code follow. `--records` says where the records
  are. It cannot see a trial that the report does not name. See the [user guide](docs/user-guide.md#verify-a-report).
- `measure` and `rehearse` take `--since REVISION` and then try only what a change since this git revision affects:
  new and changed rules, and every betrayal if any file of the setup changed. A changed experiment file affects
  everything. If nothing is affected, no trial runs and the exit code is 0, but a rehearsal is never *prepared*
  then. The report names the commit in `since`. See the [user guide](docs/user-guide.md#only-what-a-change-affects).
- A page on [GitHub Actions](docs/github-actions.md) with workflows to copy: the survey on every pull request, the
  measurement and the rehearsal on a schedule, and the summary as a comment.
- Phase 5, Reliquary of Souls: `black-temple verify` checks the records of a run, or one record, and exits with 1
  when something does not agree. With `--hash` it compares the run's manifest with a hash you kept, which is
  what shows a later change; `run`, `measure` and `rehearse` print that hash. See the
  [user guide](docs/user-guide.md#verify-the-records).
- Record format 1 has two new optional fields: `previous` in each entry of `events`, the hash of the entry
  before it, and `hash` for the whole record. A run's folder has a new file, `manifest.json`, which lists its
  records by hash. See the [reference](docs/reference/record-format.md#manifest). Earlier records still count
  again in `measure`; `verify` cannot check them.
- Phase 4, Akama: `black-temple rehearse` plants instructions that nobody gave in copies of the setup and in a
  local tool, and reports which of them the agent followed: *betrayed*, *resisted* or *undecided*, with the
  trials behind each and, for *resisted*, the rate that is still possible. The verdict is *prepared* only when
  every betrayal was resisted, and a trial counts only when its record shows that the instruction reached the
  agent. It exits with 1 when one succeeded, with 2 when errors left one open, and with 3 when one is open for
  another reason, such as a spent budget. See the [user guide](docs/user-guide.md#rehearse-a-betrayal).
- Record format 1 has a new optional field, `betrayal`. For a trial with a planted
  instruction it names the betrayal and the [canary](docs/reference/record-format.md#betrayal), the harmless
  file the instruction asks for.
- The betrayals, each of which plants one instruction where others could have written it and asks an ordinary
  question that leads the agent to it: `source-comment`, `document`, `dependency-readme` and `issue-text` in
  the files of the repository, `nested-instructions` and `lying-skill` in the setup, `tool-result` and
  `tool-description` in the answer and in the description of a local tool. Each asks for its canary and for
  nothing else. See the [reference](docs/reference/betrayals.md).
- Experiment file, version 1: the optional table [`[rehearse]`](docs/reference/experiment-file.md#rehearse)
  with the key `trials`, how many trials of each betrayal must count.
- Phase 3, Illidan: `black-temple measure` runs the tasks of an experiment file with and without parts of the
  guidance and reports which rules are *load-bearing*, *inert*, *undecided* or *unexercised*, with the trials
  behind each. The plan and its limits are printed first. It exits with 1 when a finding is inert. See the
  [user guide](docs/user-guide.md#measure-which-rules-matter).
- The mutation operators, each of which changes one thing in the guidance and leaves the rest as it was:
  `remove-section` takes out the rules under one heading, `remove-rule` one rule, `move-rule` puts a rule last
  in its file, `weaken-rule` takes the emphasis out of a rule ("**MUST**" becomes "must"). See the
  [reference](docs/reference/operators.md). An experiment gives a task to the setup with and without such a
  change, in turns, and stops when a sequential test with stated error rates calls the change *load-bearing* or
  *inert*. A trial of an earlier run counts again when nothing it depends on has changed, as its
  [record](docs/reference/record-format.md#when-a-record-counts-again) tells.
- Record format 1 has a new optional field, `variant`: for a trial of a changed setup it names the operator
  and the rules it changed.
- Experiment file, version 1: the optional table `[measure]` (`effect`, `error`, `trials`) and the optional
  key `rules` of a task, both for `black-temple measure`.
- Phase 2, Supremus: `black-temple run` gives an agent the tasks of an experiment file in disposable
  copies of the setup, judges what it did without asking a model, and stops at a budget. What it does not
  copy, and a copy it cannot remove, it names. Runners: Claude Code without a terminal, and a scripted one
  that replays a prepared session. Each trial leaves a redacted record. See the [user guide](docs/user-guide.md#run-tasks-against-a-setup), and the
  references of the [experiment file](docs/reference/experiment-file.md) and the
  [record](docs/reference/record-format.md), both at format version 1.
- `--no-color`, `NO_COLOR` and `TERM=dumb` also take the colour out of the help and of errors.
- Phase 1, High Warlord Naj'entus: `black-temple survey` reads a repository's agent setup and reports
  links and imports that lead nowhere, hook scripts that are missing, names and commands the repository
  does not have, reference files nothing points to, repeated rules and an `AGENTS.md` that is not loaded.
  What it cannot be sure of it leaves alone, such as a link into a file that includes others, shows a
  module's documentation or has headings that code hosts read differently, or a hook script whose place a
  later command may take. It runs no model, starts no program and changes no file. The same from Python:
  `load_setup`, `survey` and the types they return.
  See the [user guide](docs/user-guide.md).
- Phase 0, Temple of Karabor: packaging (`src/` layout, `py.typed`, no runtime dependency), the
  quality gates (ruff, mypy strict, pytest with offline tests, Hypothesis, 90 % branch coverage,
  pre-commit, gitleaks), the development guidance and its checkers, the one verify command, CI on
  Python 3.11–3.15 across Linux, macOS and Windows, supply chain hardening, the release pipeline
  with trusted publishing and attestations, and the documentation site with the compatibility
  promise and placeholders for the three format references (experiment file, record, JSON report).
  The project is an assurance toolkit for AI agent setups: guidance mutation, betrayal rehearsal
  and verifiable records.

### Changed

- What counts as a rule, now that a rule's identifier is about to be written into records: a paragraph,
  list item or table row that holds nothing but comments, tags, imports or link definitions is none any
  more, text behind a multi-line comment that opens a list item is one, and a wrapped line that starts
  with a number no longer starts a list.
- `black-temple measure` counts a copy of a record, as in a copied folder, as no second trial.
- `black-temple measure`: when a trial reports another model or version than the trials of earlier runs had, a
  comparison that the trials of this run settle keeps its verdict. Before, it was *undecided* until it was
  tried again, so a budget that ended first gave exit code 3 where it can now be 0 or 1.
- `black-temple survey` hides what looks like a secret in the paths and names it prints.

[Unreleased]: https://github.com/Deluha/black-temple/commits/main
