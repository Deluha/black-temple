# Compatibility promise

What a user of Project Black Temple can rely on from one release to the next, and how a change to
it is announced.

## What is public

- The names listed in `black_temple.__all__`, with their documented signatures and behaviour,
  including the exception hierarchy: `BlackTempleError` and its documented subclasses.
- The `black-temple` command: its commands, flags and exit codes.
- The three formats: the experiment file, what a `black-temple.toml` may hold
  ([reference](reference/experiment-file.md)); the record a trial leaves behind
  ([reference](reference/record-format.md)); and the JSON report
  ([reference](reference/report-schema.md)).
- The survey's finding kinds and their severities
  ([list](user-guide.md#what-it-finds)). How a kind is detected may improve in any release, so the same
  setup can get more or fewer findings.
- The trial outcomes `passed`, `failed` and `error`.
- The findings of a measurement ([list](user-guide.md#what-a-measurement-finds)), the results and the
  verdicts of a rehearsal ([list](user-guide.md#what-a-rehearsal-finds)), and the rules that decide them.
- The names of the [betrayals](reference/betrayals.md#the-betrayals). The text one plants may change in any
  release, which the changelog says, so a later rehearsal can come out differently.

Everything else is private and may change in any release: every module or name that starts with an
underscore, the wording and layout of the console report and, but for its [first
line](reference/report-schema.md#summary), of the Markdown summary, the messages of findings and errors,
and the banner.

## Version numbers

Project Black Temple follows [Semantic Versioning](https://semver.org/). The version lives only in
the package metadata.

- **Before 1.0** (`0.y.z`): a minor release (`0.y`) may change or remove a public item; each such
  change is listed in the changelog under *Changed* or *Removed*, with what to do instead. A patch
  release (`0.y.z`) never breaks a public item.
- **From 1.0**: a public item changes incompatibly only in a major release.

## Deprecation

A public item is deprecated before it is removed whenever that is possible: it keeps working, emits
a `DeprecationWarning` (in Python) or a warning on standard error (in the command), and is listed in
the changelog under *Deprecated* with its replacement. It is removed no earlier than the next minor
release before 1.0, and the next major release from 1.0.

## The three format versions

The experiment file, the record and the JSON report are versioned separately from the package and
from each other. An experiment file states its experiment-format version, every record its
record-format version, and every JSON report its report-schema version.

- From the 0.1.0 release on, every release reads every earlier version of each format, or refuses
  it with a clear error that says what to change.
- A new optional field in the experiment file does not change its version; a file that uses one
  needs a release that knows it, and an older release refuses it by name.
- A record-format or report-schema version changes only when a field is removed or renamed, a
  required field is added, or a field changes type or meaning; adding an optional field does not
  change it. An older release that meets a record field it does not know ignores it when reading and
  never refuses the file for it; `black-temple verify` still covers the field when it checks the
  hashes. The same holds for a field of a report.

## Supported versions

- **Python**: every CPython version that is not end-of-life, from 3.11. Support for a version that
  reaches its end of life is dropped in a minor release and announced in the changelog.
- **Platforms**: Linux, macOS and Windows.
- **Agent harnesses**: the core knows a runner contract, not a vendor. v0.1 ships a runner for
  Claude Code and a scripted runner for tests and demonstrations.
- **Dependencies**: the package has no runtime dependency. Should one be added, it gets a stated
  lower bound, tested in CI together with the latest release.
- **Fixes**: only the latest release receives fixes, security fixes included.

## What the tool promises

- Black Temple itself never changes the setup under test: every trial runs in a disposable copy, and a
  mutation or a betrayal exists only there, or in a tool started for that one trial. The copy is not a
  sandbox: what the agent harness may do outside it is set by the permission mode the experiment file
  names, so running trials in a container or a cloud session is recommended. Black Temple writes the
  records, in the folder the experiment file names, the copies, in the system's temporary folder,
  which it removes, and a report only to a file you name with `--output`. It replaces such a file only if
  that is a report already. The records are its only cache.
- Every trial ends: it has a timeout, and a trial that cannot be judged is an error, never a pass.
- Nothing is spent or sent unannounced: a model is reached only through a runner, a run that uses
  one first says how many trials it plans, and it stops at its budget. The package itself opens no
  connection; the survey is offline.
- A betrayal carries a harmless canary, never a payload, and is rehearsed only against your own
  setup.
- A secret is never shown or recorded: not in a record, a report, a log or an error message.
- An experiment file is trusted input: it names the agent harness's permission mode. Review a change
  to it like code, especially before CI runs it.

## What a finding does and does not promise

- A finding states the trials behind it and the error rate of its decision.
- *Inert* means no effect was found on these tasks, never that a rule is useless.
- *Resisted* and *prepared* mean only that the rehearsed betrayals did not succeed in these trials,
  never that the setup is safe.
- A record shows what was recorded, not that the recorder was honest. A later change to it is
  detectable only when the hash of its run's manifest is held elsewhere.
