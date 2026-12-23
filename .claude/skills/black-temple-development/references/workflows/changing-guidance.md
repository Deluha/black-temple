# Changing guidance

Guidance is `CLAUDE.md`, everything under `.claude/` and `evals/`. All of it is ask-first; what a
phase's sign-off already covers is in [conventions.md](../conventions.md#ask-first). What the guidance checker
enforces is in [checkers.md](../checkers.md#check_guidance_integritypy).

## Preconditions

- The fact's one home is found with the [routing table](../../SKILL.md); no second copy is created.
- Budgets: `CLAUDE.md` stays within its G2 budget (rewrap or tighten a line rather than raise it);
  path rules and command skills stay pointer-only (G4, G5).
- Model tiers (an agent's `model` and `effort`) are named only in the agent's frontmatter and the
  [roles table](../recipes.md#roles); G6 keeps the two equal.
- `evals/evals.json` is not read inside a session: `.claude/settings.json` denies `Read(evals/**)` so
  the expected answers stay hidden from the agent they test. Only the Read tool is denied: git and
  the shell leave `evals/` out by convention (`git diff <range> -- . ':!evals'`), the session's own
  diff reads included. The owner edits the evals outside a session; checker G7 still validates them.

## Steps

1. **Ask first**, in the [decision format](../recipes.md#decision-format).
2. Edit the one home and link to it from anywhere else. A new reference or workflow gets exactly one
   routing row in the [routing table](../../SKILL.md) (G3).
3. A moved text is verbatim: only its heading level and its file change. Prove it with a word-level
   comparison (old text against new, headings stripped) and quote the result in the pull request.
4. Before renaming or re-levelling a heading, grep the old anchor repository-wide and update every
   pointer to it; the checker reports a dead one (G1).
5. A new permission gate in `.claude/settings.json` changes together with its ask-first bullet in
   `CLAUDE.md`, its row in the [ask-first table](../conventions.md#ask-first) and the list's row in
   [qa-and-ci.md](../qa-and-ci.md#permissions).
6. Prefer a mechanical guard over a guidance line ([lessons loop](../recipes.md#lessons-loop)).
7. The `reviewer` reviews the diff; the session then runs
   [the verify command](../qa-and-ci.md#verify) once, after the last fix.

## Verification

- [ ] `uv run python tools/verify.py --only guidance` reports nothing for the touched files.
- [ ] `uv run pytest tests/tools/test_check_guidance_integrity.py tests/tools/test_check_docs_sync.py`
      when a checker or a budget constant changed.
- [ ] `uv run pre-commit run actionlint --all-files` when a workflow changed.
- [ ] The routing and ask-first prompts of `evals/evals.json` are run by the owner in a fresh session
      before a change to `CLAUDE.md`, the skill or `.claude/rules/` merges; the result is in the pull
      request.
- [ ] A moved text has its word-level comparison in the pull request.

## Docs to update

- [checkers.md](../checkers.md) when a checker rule or a budget changes (docs-sync needs it for
  `tools/`).
- [qa-and-ci.md](../qa-and-ci.md) when a hook, a permission gate or a workflow changes (docs-sync needs
  it for `.claude/hooks/`, `.github/workflows/` and `.pre-commit-config.yaml`).
- The [roles table](../recipes.md#roles) when an agent is added or its model, effort or tools change.
