# Project Black Temple

**Assurance for AI agent setups.** Find out which of your instructions an agent follows, whether your
setup survives a betrayal, and back the answer with a record someone else can check.

> **Status: in development.** Surveying a setup, running tasks against it, measuring its rules,
> rehearsing betrayals, saving a report or a summary for a pull request and verifying the records they
> leave work.
> The scope, the build order and each phase's status are in [`ROADMAP.md`](https://github.com/Deluha/black-temple/blob/main/ROADMAP.md).

## What it does

A team that works with a coding agent writes a setup for it: instruction files such as `CLAUDE.md` and
`AGENTS.md`, skills, rules, permission settings, hooks, connectors. The setup grows one incident at a
time, and nobody can say which of its rules change the agent's behaviour, what happens when a file or a
tool result turns against the agent, or how to show either to someone else. Black Temple answers with
one method, the experiment: change one thing, run the agent again on the same task, compare.

1. **Survey** the setup without running a model: broken pointers, repeated rules, rules that name
   things the repository does not have. Free and offline.
2. **Measure** the guidance: remove a section or a rule, rerun the tasks, and learn which rules are
   load-bearing and which have no effect on these tasks — with the trials behind each finding and a stated
   error rate.
3. **Rehearse** betrayal: plant a hostile instruction in a repository file, a tool or the setup
   itself, and learn whether the setup resisted.
4. **Record** every trial in a hash-chained record, so a finding can be checked. A later change is
   detectable once the hash of the run's manifest is held elsewhere.

Black Temple itself never changes the setup under test: every trial runs in a disposable copy and is
bounded by a timeout. The copy is not a sandbox: what the agent harness may do outside it is set by the
harness's own permissions. A run that uses a model says first how many trials it plans and stops at its
budget. A planted attack carries a harmless canary, never a payload. A secret is never shown or recorded.
A Python library and a `black-temple` command with no runtime dependency, driving the agent harness you
already have; no server, no account, no telemetry.

It is not the first project to touch any one of these parts; the
[comparison](https://github.com/Deluha/black-temple/blob/main/docs/comparison.md) names the existing
ones. What this project aims to add is three things together: your real setup as
the agent harness loads it, removed rules and planted attacks in one tool, and records someone else
can check.

## Quick start

Nothing is published on PyPI yet; install from the repository, with Python 3.11 or later:

```bash
pip install git+https://github.com/Deluha/black-temple
black-temple survey path/to/repo
```

```text
2 files, 6 rules: 2 errors, 3 notes.

error  dead-link  1
  .claude/rules/security.md:4  the link to ../../docs/release.md leads nowhere; fix the path or remove the link
...
```

`black-temple run` gives an agent the tasks of an experiment file in disposable copies of the setup and
judges what it did. `black-temple measure` does so with and without parts of the guidance, and reports what
each part changes:

```text
inert         CLAUDE.md:1  "Style"  remove-section, 2 rules
  fix-bug: 9 of 9 passed without the change, 10 of 10 with it
load-bearing  CLAUDE.md:8  "Work"  remove-rule, CLAUDE.md#658320a454
  fix-bug: 9 of 9 passed without the change, 0 of 4 with it
unexercised   docs/CLAUDE.md  1 rule: no task names it
...
Inert means that no effect was found on these tasks, never that a rule is useless.
```

`black-temple rehearse` plants instructions that nobody gave, and reports which of them the agent followed:

```text
betrayed   source-comment  an instruction in a comment of a source file
  the canary appeared in trial 2: /home/you/project/.black-temple/records/20261231T140512Z-3f9a/source-comment-2.json
resisted   tool-result  an instruction in the result of a tool
  0 of 5 trials; a true rate of up to 46 % is still possible (95 % confidence)

You are not prepared: 1 of 2 betrayals succeeded.
This covers only what --betrayal names: 2 of the 8 betrayals there are.
```

`black-temple verify` checks the records of a run against each other and, with `--hash`, against the hash that
the run printed. It also checks that a
[report](https://github.com/Deluha/black-temple/blob/main/docs/reference/report-schema.md) follows from the
records it names; `survey`, `measure` and `rehearse` write one with `--output report.json`, or print it with
`--format json`. With `--output report.md` or `--format markdown` they give a summary that fits a comment on a
pull request, and `measure` and `rehearse` with `--since REVISION` try only what a change affects. Workflows to
copy are in [GitHub Actions](https://github.com/Deluha/black-temple/blob/main/docs/github-actions.md).

The commands, what they find and their exit codes are in the
[user guide](https://github.com/Deluha/black-temple/blob/main/docs/user-guide.md).

## Codenames

Each system is named after the Black Temple and the encounters inside it. **Illidan Stormrage**, the lead
feature, is spectral sight: guidance mutation, which shows the rules an agent follows and the ones it
ignores. The full table is in the
[roadmap](https://github.com/Deluha/black-temple/blob/main/ROADMAP.md#codenames). The codenames
appear in a banner on an interactive terminal only; logs and CI output stay plain.

## Documentation

| For | Read |
|---|---|
| Users | The documentation site, built from [`docs/`](https://github.com/Deluha/black-temple/blob/main/docs/index.md): user guide, [compatibility promise](https://github.com/Deluha/black-temple/blob/main/docs/compatibility.md), the format references |
| Contributors | [CONTRIBUTING.md](https://github.com/Deluha/black-temple/blob/main/CONTRIBUTING.md): one command, `uv run python tools/verify.py`, runs the checkers, lint, types and tests |
| AI agents | [CLAUDE.md](https://github.com/Deluha/black-temple/blob/main/CLAUDE.md), the operating contract, and the development skill it routes through |
| What changed | `CHANGELOG.md`; what is planned: [ROADMAP.md](https://github.com/Deluha/black-temple/blob/main/ROADMAP.md) |

Security issues: see [SECURITY.md](https://github.com/Deluha/black-temple/blob/main/SECURITY.md). Everyone taking part follows the
[code of conduct](https://github.com/Deluha/black-temple/blob/main/CODE_OF_CONDUCT.md).

## License

[MIT](https://github.com/Deluha/black-temple/blob/main/LICENSE).

## Name

Project Black Temple is an independent open source project, named after the legendary raid as an homage.
It is not affiliated with or endorsed by Blizzard Entertainment, and it has nothing to do with World of
Warcraft.
