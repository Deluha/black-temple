# Adding a CLI command

The `black-temple` command is an entry point (R8): it parses arguments, calls private modules, and maps
results to output and exit codes. A new command, flag or exit code is an ask-first item.

1. **Ask first** with the command's usage line, flags, exit codes, sample output and any new public
   name ([decision format](../recipes.md#decision-format)).
2. Put the logic in a private module, the command's arguments in `_cli.py`, and its flow and output in a
   module under `_commands/`;
   `__main__.py` holds only the flow, within checker C4's line budget.
3. Reuse the shared flags and their meaning ([style.md](../style.md#cli-flags)); no flag carries a
   secret.
4. All output goes through `black_temple._console` (C1); the banner only on an interactive terminal.
5. A command that runs trials states the trials it plans and its budget before the first one (R5).
6. Test the exit codes and the output shape, including `--quiet`.
7. Document the command under `docs/` and add a changelog entry (R7).
8. The `reviewer` reviews the diff; the session then runs
   [the verify command](../qa-and-ci.md#verify) once, after the last fix.
