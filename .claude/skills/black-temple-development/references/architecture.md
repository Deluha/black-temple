# Architecture

Where things live and how a run moves. The codename list and the phase plan are in
[ROADMAP.md](../../../../ROADMAP.md#codenames); this file maps them onto modules.

## Module map

All modules are private (`_*.py`) except the public package `__init__.py` and the declared entry
points. Planned modules carry the phase that adds them.

| Module | Codename | Holds | Phase |
|---|---|---|---|
| `black_temple/__init__.py` | — | The public API: re-exports and `__all__` | 0 |
| `_versions.py` | — | The format-version registry: plan-format and report-schema versions | 1 |
| `_errors.py` | — | The exception hierarchy, rooted at `BlackTempleError` | 1 |
| `_messages.py` | — | Console message helpers | 1 |
| `_contract.py` | High Warlord Naj'entus | The check contract, the result, outcome and severity types, the registry of check kinds | 1 |
| `_plan.py` | Akama | Loading and validating `black-temple.toml` | 1 |
| `_checks/` | — | One module per family of check kinds | 1 |
| `_checks/environment.py` | Shade of Akama | `env` | 1 |
| `_engine.py` | Illidan Stormrage | Running a plan and deriving the verdict | 1 |
| `__main__.py` | Warglaives of Azzinoth | The `black-temple` command (entry point, flow only) | 2 |
| `_console.py` | Warglaives of Azzinoth | The console report and the banner | 2 |
| `_select.py` | Warglaives of Azzinoth | Narrowing a plan by tag and name | 2 |
| `_exit_codes.py` | Warglaives of Azzinoth | The exit-code registry | 2 |
| `_warden.py` | Maiev Shadowsong | Timeouts, bounded parallel execution, redaction | 3 |
| `_exec.py` | Maiev Shadowsong | The program runner | 3 |
| `_checks/gear.py` | Mother Shahraz | `python`, `package`, `executable` | 4 |
| `_checks/ground.py` | Supremus | `path`, `disk` | 4 |
| `_report.py` | Warglaives of Azzinoth | The JSON report | 5 |
| `_output.py` | Warglaives of Azzinoth | Writing a report to a file | 5 |
| `_guard.py` | Warglaives of Azzinoth | `require` and `NotPreparedError` | 5 |
| `_checks/network.py` | Illidari Council | `dns`, `tcp`, `tls`, `http` | 6 |

The guarded modules — the exemptions checkers C2 and C3 know — are `_exec.py`, the only module that
may start a program; `_output.py`, the only module that may write a file; and `_checks/network.py`
(or a package of that name), the only code that may import a network module.

## A run

1. **Load.** `_plan.py` reads the plan, validates it against the registry of kinds and reports every
   problem at once.
2. **Select.** The caller's tags and names narrow the plan; a selection that matches nothing is an
   error.
3. **Run.** The engine hands each check to its kind and turns an exception inside it into an
   `error` result. From Phase 3 the call goes through the warden, which enforces the timeout and
   reports an overrun as an `error` result too.
4. **Decide.** The verdict is derived from the results alone: *not prepared* when a `required` check
   failed or could not be evaluated.
5. **Report.** The console report, the JSON report and the exception raised by `require` are views of
   the same verdict; the entry point maps it to an exit code.

## Format versions

Two independent versions live in `_versions.py`: the plan-format version, which a plan states in its
`format` key, and the report-schema version, written into every JSON report. Their published
references are [plan-format.md](../../../../docs/reference/plan-format.md) and
[report-schema.md](../../../../docs/reference/report-schema.md); what users may rely on is in
[compatibility.md](../../../../docs/compatibility.md).
