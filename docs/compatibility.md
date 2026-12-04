# Compatibility promise

What a user of Project Black Temple can rely on from one release to the next, and how a change to
it is announced.

## What is public

- The names listed in `black_temple.__all__`, with their documented signatures and behaviour.
- The exception hierarchy: `BlackTempleError` and its documented subclasses.
- The `black-temple` command: its commands, flags and exit codes.
- The plan format: what a `black-temple.toml` may hold ([reference](reference/plan-format.md)).
- The outcomes of a check and the rule that derives the verdict from them.
- The JSON report schema ([reference](reference/report-schema.md)).

Everything else is private and may change in any release: every module or name that starts with an
underscore, the wording and layout of the console report, and the banner.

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

## The two format versions

The plan format and the report schema are versioned separately from the package and from each
other. A plan states its format version; every JSON report states its schema version.

- From the 0.1.0 release on, every release reads every earlier plan-format version, or refuses it
  with a clear error that says what to change.
- A new optional field or a new check kind does not change the plan-format version; a plan that
  uses one needs a release that knows it, and an older release refuses it by name.
- A report-schema version changes only when a field is removed, renamed or changes meaning; adding
  a field does not change it.

## Supported versions

- **Python**: every CPython version that is not end-of-life, from 3.11. Support for a version that
  reaches its end of life is dropped in a minor release and announced in the changelog.
- **Platforms**: Linux, macOS and Windows. A check kind that cannot work on a platform reports
  `skipped` there and says why.
- **Dependencies**: the package has no runtime dependency. Should one be added, it gets a stated
  lower bound, tested in CI together with the latest release.
- **Fixes**: only the latest release receives fixes, security fixes included.

## What a verdict does and does not promise

- A check observes and never changes: no check writes, deletes, moves, installs or repairs.
- Every check ends: it has a timeout, and a check that cannot be evaluated is reported as an error.
- No connection is opened except by a network check, to the host its plan entry names.
- A secret is never shown in a result, a report, a log or an error message.
- A verdict describes the moment it was taken. It is not a guarantee about the minutes after it, and
  a plan is trusted input: run only plans you would run as a script.
