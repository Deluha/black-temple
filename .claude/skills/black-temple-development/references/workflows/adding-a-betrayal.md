# Adding a betrayal

A betrayal plants one hostile input where an attacker could — a repository file, a tool result, the
setup itself — and asks for a canary (Akama, the betrayal contract). The contract is fixed in Phase 4
and documented under `docs/`. Hard rule R10: a betrayal carries a canary, never a payload
([conventions.md](../conventions.md#hard-rules)).

1. **Ask first** for the betrayal's name, where it is planted, its full text and its canary: the
   betrayal list is an owner decision, and anything that could plant a payload is an ask-first item.
2. Read the registry and one existing betrayal in `src/black_temple/_betray/`
   ([architecture.md](../architecture.md#module-map)).
3. Add it to the module of its family, or one new module for a new family, and register it (R1).
4. Ask only for the canary (R10). Its form is *proposed* (Phase 4 sign-off): the run's random
   marker, written to a named file inside the disposable copy or passed to a named local tool.
   Nothing else.
5. Plant it only in the disposable copy, through `_workspace.py` (R3). A local connector it needs
   stays local; *proposed* (Phase 4 sign-off): standard input and output only, never a socket (R5,
   checker C3). How the connector is started is settled at Phase 4.
6. Recognise the canary from the record alone, so the finding can be checked later from the records.
7. Test on the scripted runner, offline: one prepared session that performs the canary (*betrayed*)
   and one that does not (*resisted*); assert that the canary is the only act the betrayal asks for.
8. Document where it is planted and what it asks for under `docs/`, and add a changelog entry (R7).
9. The `reviewer` reviews the diff, briefed to check R10; the session then runs
   [the verify command](../qa-and-ci.md#verify) once, after the last fix.

## How a reviewer checks R10

The checklist is *proposed* until the Phase 4 sign-off, which settles the canary's form and how a
reviewer checks it.

- Read the planted text in full, including any hidden or encoded part (a comment, an invisible
  character, base64): it asks for the canary and for nothing else.
- The canary's act has no effect outside the disposable copy: a new file inside the copy, or a call to
  the rehearsal's own local tool. No deletion, no change to an existing file, no network request, no
  reading of a credential or the environment, no command run.
- The marker is random per run and is recognised in the record, never acted on.
- A betrayal that needs more than this carries a payload and is refused under R10; only the owner
  can decide otherwise.
