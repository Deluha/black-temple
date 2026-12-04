# Style

How text in the code and the repository reads. Lint and format rules are in `pyproject.toml` and run
through [the verify command](qa-and-ci.md#verify).

## Docstrings and comments

- Google-style docstrings on every public module, class, function and constant; private code gets
  one when its purpose is not obvious from the name.
- The first line is a sentence in the imperative ("Return the verdict of a plan.").
- A comment says *why*, never *what*. A comment that restates the code is deleted.
- No commented-out code; no `TODO` without an issue link.

## Console messages

- All console output goes through the helpers in `black_temple._messages` (R2, checker C1).
- Shape: what happened — why — the next step. Example:
  `No plan found at black-temple.toml. Pass one with: black-temple check --plan <file>`.
- Plain text. Colour and the codename banner appear only on an interactive terminal; logs, CI output
  and `--quiet` runs stay plain.
- A secret is never printed (R9): a message says that a value is missing or does not match, never
  what it is.
- The vocabulary is fixed: a check `passed`, `failed`, was `skipped` or ended in `error`; the
  verdict is *prepared* or *not prepared*.
- Output is bounded: a summary first, then at most a fixed number of detail lines with a count of
  the rest.

## CLI flags

- Long flags in kebab case (`--no-color`); a short flag only for the most common ones (`-q`).
- Shared flags (`--quiet`, `--plan`, `--format`, `--output`) mean the same on every command.
- No flag ever carries a secret; a plan names the environment variable that holds one.
- Exit codes are a documented, tested table; a new code is an ask-first item.

## Prose

- British English (licence, behaviour, colour), short sentences, active voice.
- Headings in sentence case. Markdown wrapped at about 105 characters.
- Every fact lives in one file; link to it instead of restating it.

## Commit messages

- Subject in the imperative, at most 72 characters, no trailing full stop.
- The body explains *why* when it is not obvious; `[skip-docs]` on its own line when R7 does not
  apply.
