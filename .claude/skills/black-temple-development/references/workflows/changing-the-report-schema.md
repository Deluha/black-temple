# Changing the report schema

The report schema is the layout of the JSON report. It is an ask-first item, and it is versioned
separately from the plan format.

1. **Ask first**, in the [decision format](../recipes.md#decision-format), with a sample report
   before and after.
2. Update the reference in `docs/reference/report-schema.md` first.
3. Adding a field keeps the report-schema version. Removing or renaming a field, or changing its
   type or meaning, bumps it in `_versions.py` (R1, R6).
4. Keep the report stable: sorted keys, LF line endings, no timestamp or duration unless the user
   asked for one, no user or machine name, and never a secret (R9).
5. The console report is not covered by the schema; its wording may change in any release.
6. Changelog entry under *Added* or *Changed*, naming the report-schema version (R7).
7. Run [the verify command](../qa-and-ci.md#verify), then the `reviewer`.
