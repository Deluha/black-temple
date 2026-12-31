# Adding a runner

A runner is the adapter that drives one agent harness and turns what the agent did into the events of
the runner contract (Supremus, `_runner/contract.py`). The engine knows the contract, never a vendor.
The contract is documented in that module.

1. **Ask first** for the harness, how the runner starts it and in which permission mode: the runner's
   name appears in experiment files, and a runner that needs a runtime dependency is a second
   ask-first item.
2. Read the contract and the scripted runner in `src/black_temple/_runner/`
   ([architecture.md](../architecture.md#module-map)).
3. One module per harness under `_runner/`, registered in the registry (R1); code specific to the
   harness lives only there.
4. Start the harness only through `_exec.py`, in the disposable copy (R3, checker C2): no shell, an
   argument list, a timeout, a minimal environment. The package itself opens no connection (R5,
   checker C3).
5. Stay within the budget: report a trial's cost where the harness gives it (R5). A trial that times
   out or whose output cannot be read is an `error`, never a pass.
6. Turn the harness's output into contract events; nothing reaches a record before it is redacted,
   and a credential is passed on only where the experiment file names its variable, and never recorded (R9).
7. Test offline on recorded output of the harness, never by starting it (R5); every other test keeps
   using the scripted runner.
8. Document the runner, the harness versions it supports and its permission mode under `docs/`, and
   add a changelog entry (R7).
9. The `reviewer` reviews the diff; the session then runs
   [the verify command](../qa-and-ci.md#verify) once, after the last fix.
