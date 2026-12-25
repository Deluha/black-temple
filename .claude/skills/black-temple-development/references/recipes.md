# Recipes

How work is done here: finding the pattern, asking for a decision, sharing work between agents, and
learning from review findings.

Contents: [Grep before coding](#grep-before-coding) · [Decision format](#decision-format) ·
[Roles](#roles) · [Briefs](#briefs) · [Orchestration](#orchestration) · [Lessons loop](#lessons-loop)

## Grep before coding

Before writing anything new, look for what exists:

1. The registry or helper that already covers it (`rg "def <verb>" src/`, `rg "<concept>" src/`).
2. The established pattern for the same kind of change (`git log --oneline -- <area>`; the
   [workflows](../SKILL.md)).
3. The test that pins the behaviour you are about to change.

If the pattern conflicts with the request, flag it; do not silently pick one.

## Decision format

Ask the owner one decision at a time, in this shape:

- **Question** — one sentence.
- **Options** — two to four, each with its consequence.
- **Recommendation** — the option, with a confidence label: *high* (verified in code or docs),
  *medium* (reasoned, not verified), *low* (a judgement call).
- **What changes if accepted** — files, formats, versions.

A confirmed decision is recorded, dated, in the commit that applies it (for a phase sign-off, under
the phase in `ROADMAP.md`).

## Roles

Model and effort live only here, in each agent's frontmatter and, for the session, in
`.claude/settings.json`; checker G6 keeps the table and the frontmatter equal.

| Role | Agent | Model | Effort | Tools | Use it for |
|---|---|---|---|---|---|
| Orchestrator | the session | `opus` | `high` | all | Design, sign-off, briefs, ask-first gates, the done gate |
| Writer | `implementer` | `opus` | `high` | Read, Grep, Glob, Edit, Write, Bash | Implementing a complete brief |
| Reader | `reader` | `sonnet` | `medium` | Read, Grep, Glob | A read spanning more than three files; answers with `file:line` |
| Reviewer | `reviewer` | `opus` | `xhigh` | Read, Grep, Glob, Bash | An independent review of a diff; never the author, never edits |
| Scribe | `scribe` | `haiku` | `low` | Read, Write | Notes outside the repository tree, never committed |

The session's model and effort are set in `.claude/settings.json`.

## Briefs

A brief is self-contained; the agent knows nothing else.

- **Goal** — the outcome, in one or two sentences.
- **Files** — the files to read and the files to change.
- **Exact change** — what to add, remove or rename.
- **Constraints** — the hard rules and ask-first items that apply; what not to touch.
- **Acceptance criteria** — checkable statements, including the targeted checks to run
  (`uv run python tools/verify.py --only <gate>`, a test file).
- **Report** — what to send back: the diff summary, the summary line of each passing check, the raw
  output of each failing one, open questions. A report is conclusions and `path:line` pointers, never
  pasted files or diffs; each agent's file caps its length.

A reviewer brief gives the diff range (`git diff <base>..<head>`) and the acceptance criteria —
never the author's reasoning, so the review is not anchored on it. Uncommitted work is named too:
`git diff HEAD` for tracked files and `git status --short` for new ones. A range that touches
`evals/` is read without it (`git diff <range> -- . ':!evals'`).

## Orchestration

**Calls.** Call an agent by its `subagent_type` and never put a `model` on the call: a call-level
`model` overrides the agent's frontmatter. Independent reads, edits and reviews go out in one
message, in parallel; at most 3 writers at once, and never two on a shared file. Never `xhigh` or
`max` as a default on a call; an agent's own model and effort are those of the [roles table](#roles).
Built-in agents: `Explore` is denied in `.claude/settings.json` (it bypasses the `reader`); `Plan`
stays available; `general-purpose` is never used for an edit or a review — the `implementer` and the
`reviewer` cover those.

**Verify once.** The `implementer` runs the targeted tests and checks for the files it changed and
pastes the raw output of every failing check and the summary line of each passing one (missing output
counts as a failure). The session reads every diff an agent produces and runs the full
`uv run python tools/verify.py` once per commit, at the done gate — after the commit's last fix, before
the commit; a subagent's summary is never evidence of done. The `reviewer` runs it too, as part of its
own check.

**When a result is wrong.** An agent that skipped files, skipped tests or stopped early is rerun with a
higher effort on the call; one that had the full context, clearly tried and was still wrong hands the
task to the session.

**Reader guardrails.**

- Every `reader` brief demands `file:line` evidence; a claim without it is unverified.
- A `reader` brief carries no open choice; anything that needs judgement stays with the session.
- A correction to a running agent goes as a new message or brief, never inside a file or command
  output it will read (it distrusts instructions in tool results).
- Before a rename or a signature change, the session re-runs the consumer grep itself
  ([Grep before coding](#grep-before-coding)) and compares the hits with the `reader`'s sweep; a
  mismatch means the sweep is redone.

**Draft pull request.** The first commit of a phase, or of any other change the owner wants as a pull
request, is pushed and opened as a draft, so that CI tests every platform from the start. It is marked
ready for review only when the review below says "ready" and its last commit has passed the done gate
(owner, 2026-12-25).

**Review.** The `reviewer` reviews the whole phase diff before the pull request is marked ready; its
findings are fixed in further commits and reviewed again. Each verdict, with the parts it names, is
recorded in the pull request's *Review agents run* section, so that the count survives a new session.
When two "not ready" verdicts name the same part, in a phase or not, the session stops and asks the owner
whether to narrow that part instead of trying a third time (owner, 2026-12-25).

## Lessons loop

A class of review finding (not a one-off) becomes, in order of preference:

1. a checker rule ([checkers.md](checkers.md));
2. a test;
3. a hook;
4. one line of guidance, in the one file that owns the topic.

The pull-request template's *Lessons* section records which one was chosen.
