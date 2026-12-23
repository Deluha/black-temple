# Adding a mutation operator

An operator makes one mutation: one change to the guidance, such as removing a rule (Illidan
Stormrage, the operator contract). The contract is fixed in Phase 3 and documented under `docs/`.

1. **Ask first** for the operator's name and what it changes, with a rule before and after: the
   operator set is an owner decision, and its name appears in experiment files and reports
   ([changing-a-format.md](changing-a-format.md)). An operator that needs a runtime dependency is a
   second ask-first item.
2. Read the registry and one existing operator in `src/black_temple/_mutate/`
   ([architecture.md](../architecture.md#module-map)).
3. Add the operator to the module of its family, or one new module for a new family, and register it
   in the registry (R1); never branch on an operator name elsewhere.
4. Make exactly one change, so a finding names one cause. The operator returns the changed guidance;
   `_workspace.py` writes it into the disposable copy, never into the setup under test (R3, checker
   C2).
5. Keep it deterministic: the same setup and rule give the same variant, byte for byte, so the cache
   and the records can rely on its hash. A rule the operator cannot apply to is skipped, never an
   exception.
6. Test on the scripted runner and on a setup the test builds itself (`tmp_path`), offline (R5); add
   a property-based test that every other rule's text and identifier stay unchanged; only rules
   identical to the changed one in the same file may be renumbered.
7. Document the operator under `docs/` and add a changelog entry (R7).
8. The `reviewer` reviews the diff; the session then runs
   [the verify command](../qa-and-ci.md#verify) once, after the last fix.
