# Style

How text in the code and the repository reads. Lint and format rules are in `pyproject.toml` and run
through [the verify command](qa-and-ci.md#verify).

## Docstrings and comments

- Google-style docstrings on every public module, class, function and constant; private code gets
  one when its purpose is not obvious from the name.
- The first line is a sentence in the imperative ("Return the findings of an experiment.").
- A comment says *why*, never *what*. A comment that restates the code is deleted.
- No commented-out code; no `TODO` without an issue link.

## Console messages

- All console output goes through the helpers in `black_temple._console` (R2, checker C1).
- Shape: what happened — why — the next step. Example:
  `Budget spent after 40 of 60 trials; 3 comparisons stopped early. Raise it in the experiment file.`
- Plain text. Colour and the codename banner appear only on an interactive terminal; logs, CI output
  and `--quiet` runs stay plain.
- A secret is never printed (R9): a message says that a value is missing or does not match, never
  what it is.
- Use the [ROADMAP words](../../../../ROADMAP.md#words) and the outcome names its phases give, never
  a synonym. The outcome names are *proposed* until their phase's sign-off: trial outcomes at Phase 2,
  finding names at Phase 3, betrayal results and the verdict rule at Phase 4 — including how an
  *undecided* betrayal counts toward the verdict.
- *Inert* always reads as "no effect found on these tasks", never as "useless"; a finding names the
  trials behind it.
- A run that uses a model states the trials it plans and its budget before the first trial (R5).
- Output is bounded: a summary first, then at most a fixed number of detail lines with a count of
  the rest.

## CLI flags

- Long flags in kebab case (`--no-color`); a short flag only for the most common ones (`-q`).
- Shared flags (`--quiet`, `--format`, `--output`) mean the same on every command. Command and flag
  names are *proposed* until the Phase 1 sign-off.
- No flag ever carries a secret; a credential stays in the agent harness's own configuration.
- Exit codes are a documented, tested table; a new code is an ask-first item.

## Prose

- British English (licence, behaviour, colour), short sentences, active voice.
- Headings in sentence case. Markdown wrapped at about 105 characters.
- Every fact lives in one file; link to it instead of restating it.

## Commit messages

- Subject in the imperative, at most 72 characters, no trailing full stop.
- The body explains *why* when it is not obvious; `[skip-docs]` on its own line when R7 does not
  apply.
