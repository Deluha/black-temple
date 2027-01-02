# Architecture

Where things live and how a run moves. The codename list and the phase plan are in
[ROADMAP.md](../../../../ROADMAP.md#codenames); this file maps them onto modules.

## Module map

All modules are private (`_*.py`) except the public package `__init__.py` and the declared entry
points. Planned modules carry the phase that adds them; none exists before it.

| Module | Codename | Holds | Phase |
|---|---|---|---|
| `black_temple/__init__.py` | — | The public API: re-exports and `__all__` | 0 |
| `_errors.py` | — | The exception hierarchy, rooted at `BlackTempleError` | 1 |
| `_exit_codes.py` | — | The exit-code table | 1 |
| (per contract) | — | The other registries R1 names, each beside its contract: outcomes and kinds of judge in `_judge.py`, reasons for an error in `_runner/contract.py`, runners in `_runner/registry.py`, operators in `_mutate/registry.py`, betrayals in `_betray/registry.py` | 2–4 |
| `_text.py` | — | Text from the setup made safe to show, for messages and the console | 1 |
| `_console.py` | — | Console message helpers and the codename banner | 1 |
| `_setup/` | High Warlord Naj'entus | Discovery of the files that make up a setup; the rule model and its stable identifiers | 1 |
| `_findings.py` | High Warlord Naj'entus | The finding type and the registry of finding kinds with their severity | 1 |
| `_survey/` | High Warlord Naj'entus | The survey: findings about a setup without running a model | 1 |
| `__main__.py` | — | The `black-temple` command (entry point, flow only) | 1 |
| `_cli.py` | — | The argument parser and the table of commands | 1 |
| `_commands/` | — | One module per command: its flow and what it prints; `_trials.py` holds what those that run trials share, `_reports.py` where a report goes | 2 |
| `_versions.py` | — | The format-version registry: experiment-format, record-format and report-schema versions | 2 |
| `_fields.py` | — | Reads a table of a TOML or JSON file strictly: every key known and typed, no value in a message | 2 |
| `_config.py` | Supremus | The experiment file | 2 |
| `_task.py` | Supremus | Tasks: a prompt and the judges that score it | 2 |
| `_judge.py` | Supremus | The judges; deterministic ones only | 2 |
| `_exec.py` | Supremus | The program runner | 2 |
| `_workspace.py` | Supremus | The disposable copy | 2 |
| `_runner/contract.py` | Supremus | The runner contract and its events | 2 |
| `_runner/registry.py` | Supremus | The runners by name | 2 |
| `_runner/scripted.py` | Supremus | The scripted runner, which replays a prepared session | 2 |
| `_runner/claude_code.py` | Supremus | The Claude Code runner | 2 |
| `_trial.py` | Supremus | One trial: copy, run, judge | 2 |
| `_budget.py` | Supremus | What a run has spent, and the stop at the budget | 2 |
| `_series.py` | Supremus | What any run of trials shares: the frozen setup, one trial run, recorded and paid for, when to stop | 3 |
| `_run.py` | Supremus | The plan and the run: the trials in turns, and what the exit code says of them | 2 |
| `_record.py` | Reliquary of Souls | The record: writing it as text and reading it | 2 |
| `_redact.py` | Reliquary of Souls | What is hidden before a record or a line of output is written | 2 |
| `_output.py` | — | Writing records and reports | 2 |
| `_mutate/` | Illidan Stormrage | The operators, one module per family | 3 |
| `_scope.py` | Illidan Stormrage | Which rules each task can exercise, and which none does | 3 |
| `_experiment.py` | Warglaives of Azzinoth | The experiment: the unchanged setup against one variant, in an order that favours neither | 3 |
| `_stats.py` | Warglaives of Azzinoth | The sequential decision and its error rates; the bound beside a *resisted* betrayal | 3 |
| `_measure.py` | Illidan Stormrage | The plan and the measurement: what is tried in which order, and what the exit code says of it | 3 |
| `_cache.py` | Warglaives of Azzinoth | Trials not run again when nothing they depend on changed | 3 |
| `_betray/` | Akama | The betrayals, one module per family; their contract, with the canary and how it is recognised in a record; `connector.py`, the script the agent harness starts for a betrayal in a tool | 4 |
| `_rehearse.py` | Warglaives of Azzinoth | The plan and the rehearsal: when a betrayal is settled, the verdict, and what the exit code says of it | 4 |
| `_attest.py` | Reliquary of Souls | The manifest of a run, and the checks of `verify`; the chain is built in `_record.py` | 5 |
| `_report.py` | Illidari Council | The JSON report | 6 |
| `_summary.py` | Illidari Council | The pull-request summary, made from the fields of the report | 6 |
| `_since.py` | Illidari Council | What a change since a revision affects, read from git | 6 |
| `_recheck.py` | Reliquary of Souls | The checks of `verify` on a report and the records it names | 6 |

The guarded modules — the exemptions checker C2 knows — are `_exec.py`, the only module that may
start a program; and `_output.py` and `_workspace.py`, the only modules that may write, create,
delete or rename a file (each also as a package of that name). Checker C3 exempts no module: the
package opens no connection, and the agent harness that reaches a model is a program `_exec.py`
starts.

Checker C1 exempts `_betray/connector.py` besides `_console.py`: it speaks its protocol over
standard output and imports nothing of the package.

## A run

1. **Setup.** `_setup/` finds the files of the setup and splits its guidance into rules, each with a
   stable identifier. The survey stops here: it reports its findings and writes nothing.
2. **Tasks.** The experiment file names the tasks, each a prompt and its judges; a rule is tried only
   against the tasks that can exercise it.
3. **Trials.** For each trial `_workspace.py` makes a disposable copy, and the variant — a mutation
   from `_mutate/` or a betrayal from `_betray/` — exists only there. The runner drives the harness
   through `_exec.py` with a timeout, and the judges score what the agent did. The budget is announced
   before the first trial and stops the run at its limit; the cache skips a trial already run.
   A betrayal in a tool also brings a connector: `_trial.py` passes it to the runner in the request, and the
   harness starts it for that trial alone.
4. **Records.** Each trial leaves a record, redacted and then written by `_output.py`. Its
   entries are chained, and the run's manifest lists the records by hash.
5. **Experiment.** Trials of the unchanged setup are compared with trials of one variant until the
   sequential test decides: a rule is *load-bearing*, *inert* or *undecided*, a betrayal *resisted*,
   *betrayed* or *undecided*.
6. **Findings and verdict.** Findings are derived from the records alone, each naming the trials
   behind it. The verdict is *not prepared* when a betrayal succeeded, *prepared* when all were
   resisted, else *undecided*.
7. **Report.** The console report, the JSON report and the summary are views of the same findings;
   the entry point maps them to an exit code.

## Format versions

Three independent versions live in `_versions.py`: the experiment-format version, which an experiment
file states; the record-format version, written into every record; and the report-schema version,
written into every JSON report. Their published references are
[experiment-file.md](../../../../docs/reference/experiment-file.md),
[record-format.md](../../../../docs/reference/record-format.md) and
[report-schema.md](../../../../docs/reference/report-schema.md); what users may rely on is in
[compatibility.md](../../../../docs/compatibility.md).
