# Adding a check

A check kind answers one question about the machine and returns a result (High Warlord Naj'entus,
the check contract). The contract is fixed in Phase 1 and documented under `docs/`.

1. **Ask first** for the kind's name and its plan fields: they extend the plan format
   ([changing-the-plan-format.md](changing-the-plan-format.md)). A kind that needs a runtime
   dependency is a second ask-first item.
2. Read the registry and one existing kind in `src/black_temple/_checks/`
   ([architecture.md](../architecture.md#module-map)).
3. Add the kind to the module of its family, or one new module for a new family, and register it in
   the registry (R1); never branch on a kind name elsewhere.
4. Keep it read-only (R3, checker C2): answer from what can be observed. A program is started only
   through the runner in `_exec.py`; a connection is opened only in `_checks/network.py` (R5,
   checker C3).
5. Return a result for every case: `passed`, `failed` with what was found and what was expected,
   `skipped` when the kind does not apply on this platform, and never an exception for something
   the machine's state can cause.
6. Never put a value read from the environment, a file or a URL into a result (R9); add the
   planted-secret test.
7. Test against a state the test builds itself (`tmp_path`, `monkeypatch`), offline (R5), on every
   supported platform or with the `skipped` result where it cannot apply.
8. Document the kind and its fields under `docs/` and add a changelog entry (R7).
9. Run [the verify command](../qa-and-ci.md#verify), then the `reviewer`.
