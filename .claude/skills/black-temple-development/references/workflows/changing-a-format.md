# Changing a format

Black Temple has three formats, each with its own version in `_versions.py` and its published
reference. Any change to one of them is an ask-first item (R6).

| Format | What it is | Reference | Version |
|---|---|---|---|
| Experiment file | What a `black-temple.toml` may hold: the setup, the tasks, the runner, the budget | `docs/reference/experiment-file.md` | experiment-format |
| Record | What a trial leaves behind | `docs/reference/record-format.md` | record-format |
| JSON report | The layout of the report | `docs/reference/report-schema.md` | report-schema |

1. **Ask first**, in the [decision format](../recipes.md#decision-format): what changes, why, with a
   sample before and after, and which existing files stop loading or verifying.
2. Update the reference *before* the code.
3. Adding an optional field keeps the version. Adding a required field, removing or renaming a
   field, or changing its type or meaning, bumps that format's version in `_versions.py` (R1, R6).
4. Experiment file: validation stays strict; an unknown key is an error that names its place in the
   file, never ignored.
5. Record and report: sorted keys, LF line endings, no user or machine name, and never a secret (R9);
   a record is redacted before it is written; a report holds no timestamp or duration unless the user
   asked for one. The console report is not a format; its wording may change in any release.
6. From the 0.1.0 tag on: a file in the previous format is still read (a record still verifies), or
   refused with a clear error that says what to change; add a compatibility test with a committed
   sample of the old format.
7. Changelog entry under *Added* or *Changed*, naming the format and its version (R7).
8. The `reviewer` reviews the diff; the session then runs
   [the verify command](../qa-and-ci.md#verify) once, after the last fix.
