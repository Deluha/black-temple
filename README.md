# Project Black Temple

**Preflight readiness checks as code.** Declare what a job needs before it runs, and get one verdict:
prepared, or not prepared and why.

> **Status: in development.** No product feature has shipped yet. The scope, the build order and
> each phase's status are in [`ROADMAP.md`](https://github.com/Deluha/black-temple/blob/main/ROADMAP.md).

## What it does

A job fails forty minutes in because a variable was never set, a tool is two major versions behind, the
disk is full or a host does not answer. Each of those was knowable before the job started. Black Temple
turns the list of things a job needs into a small file kept next to the code:

1. **Declare** the requirements in a plan, `black-temple.toml`: tools and their versions, settings,
   files and directories, free space, endpoints.
2. **Check** them in one run, before the job.
3. **Read** one verdict that lists every unmet requirement at once, with what was found and what was
   expected.
4. **Gate** on it: an exit code for a pipeline, an exception for a Python job, a JSON report for a tool.

A check observes and never changes anything, every check is bounded by a timeout, a secret is checked
without ever being shown, and no connection is opened unless the plan names its host. A Python library
and a `black-temple` command with no runtime dependency; no server, no account, no agent to install.

## Quick start

Coming with the first features (Phases 1 and 2 of the roadmap). Installation will be:

```bash
pip install black-temple
```

The planned shape of a plan and of a run — a sketch, final at each phase's sign-off:

```toml
format = 1

[[check]]
kind = "env"
variable = "DATABASE_URL"

[[check]]
kind = "executable"
command = "pg_dump"
version = ">=16"
```

```text
$ black-temple check
failed  env         DATABASE_URL is not set
passed  executable  pg_dump 17.2 (>=16)

You are not prepared: 1 of 2 required checks failed.
```

## Codenames

Each system is named after the Black Temple and the encounters inside it. **Illidan Stormrage**, the lead
feature, is the verdict: the engine that runs a plan and tells you whether you are prepared. The full table
is in the [roadmap](https://github.com/Deluha/black-temple/blob/main/ROADMAP.md#codenames). The codenames
appear in a banner on an interactive terminal only; logs and CI output stay plain.

## Documentation

| For | Read |
|---|---|
| Users | The documentation site, built from [`docs/`](https://github.com/Deluha/black-temple/blob/main/docs/index.md): user guide, [compatibility promise](https://github.com/Deluha/black-temple/blob/main/docs/compatibility.md), plan format and report schema |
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
