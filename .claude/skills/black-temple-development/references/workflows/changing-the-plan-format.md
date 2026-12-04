# Changing the plan format

The plan format is what a `black-temple.toml` may hold: its top-level keys, the fields every check
shares and the fields of each kind. Any change to it is an ask-first item.

1. **Ask first**, in the [decision format](../recipes.md#decision-format): what changes, why, with a
   sample plan before and after, and which existing plans stop loading.
2. Update the reference in `docs/reference/plan-format.md` *before* the code.
3. Adding an optional field or a new kind keeps the plan-format version. Removing or renaming a
   field, or changing what an existing plan means, bumps it in `_versions.py` (R1, R6).
4. Validation stays strict: an unknown key or kind is an error that names its place in the file,
   never ignored.
5. From the 0.1.0 tag on: a plan in the previous format is still read, or refused with a clear
   error that says what to change; add a compatibility test with a committed sample of the old
   format.
6. Changelog entry under *Added* or *Changed*, naming the plan-format version (R7).
7. Run [the verify command](../qa-and-ci.md#verify), then the `reviewer`.
