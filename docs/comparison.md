# Comparison with other projects

Other open source projects already do parts of what Black Temple plans. This page says which, so you
can pick the tool that fits your question.

```{note}
Checked on 2026-12-23. None of these projects was run: the page rests on their source code or their
documentation, in the version named or, where none is, as they stood that day. They move fast,
so check their own pages before you decide. Of Black Temple itself the survey, running tasks against a
setup, measuring its rules, rehearsing betrayals and verifying the records work; signing them is planned.
```

## What is different, and what is not

| Claim | Found elsewhere |
|---|---|
| The setup is tested as the agent harness loads it | Partly. ablate-cli can let Claude Code load the setup from a working copy, and agentsmd-ab swaps whole `.claude/` folders |
| Removed rules and planted attacks in one tool | Not found |
| Records someone else can check | Partly. agentattest writes a statement about an agent run that existing tools can sign and verify, but does not measure rules or plant attacks |
| A check of the setup without a model | Yes. The linters below cover almost everything the survey reports |

Black Temple's difference is the first three together, not any one of them. The search was not
exhaustive: "not found" means that none of the projects on this page does it.

## Linters for agent guidance

They read the files and report what is wrong, without running an agent.

| Project | What it says of itself |
|---|---|
| [skillsaw](https://github.com/stbenjam/skillsaw) 0.23.0 | A configurable linter for agent skills, plugins and assistant context |
| [agnix](https://github.com/agent-sh/agnix) 0.66.2 | A linter for agent configurations: skills, `CLAUDE.md`, hooks, connectors and more |
| [@yawlabs/ctxlint](https://www.npmjs.com/package/@yawlabs/ctxlint) 0.31.3 | Checks context files, connector configuration and session data against the code base |
| [@ctxlint/ctxlint](https://www.npmjs.com/package/@ctxlint/ctxlint) 1.1.3 | A separate project of the same name, for context files and connector configuration |
| [AgentLint](https://github.com/0xmariowu/AgentLint) | Scores the setup with deterministic checks, and optional ones that use a model |

**Choose one of these** for a broad check of a setup: they look at more than Black Temple's survey does.
The survey stays small on purpose. It builds the list of rules that the later commands work on, and
reports what that list shows.

## Measuring instructions

They run the agent with and without something, and compare.

- **[ablate-cli](https://github.com/ablate-dev/ablate) 0.5.1** is the closest. It removes sections or
  single list items of an instruction file and reports the difference with a 95 % confidence interval
  and the smallest effect the run can resolve. By default it passes the file under test to the agent as
  part of the prompt, so that nothing else is in play. Its `--injection native` mode lets Claude Code
  load the file itself, but then your own hooks, plugins and connectors enter every trial.
- **[agentsmd-ab](https://github.com/DrCarles/agentsmd-ab)** runs two agents side by side in containers,
  each with its own `.claude/` folder. It does one run a side and leaves the comparison to you.
- **[agents-md-evals](https://github.com/vltansky/skills)** is an agent skill that compares a run with the
  instruction file to one without it and looks for rules the model follows anyway.
- **[`claude plugin eval`](https://code.claude.com/docs/en/plugin-evals)** is part of Claude Code. It runs
  each case three times with a plugin and three times without it, and reports the difference of the mean
  scores. Its documentation states no uncertainty for that difference.
- **[muteval](https://github.com/AshwinUgale/muteval) 0.12.0** asks the reverse question: it degrades the
  system under test and reports how many of the degraded versions your evaluation suite catches.

**Choose ablate-cli** to measure one instruction file. Black Temple measures rules across the
whole setup, and plans to measure the difference the setup makes under attack in the same tool.

## Planting attacks

- **[mcpbait](https://github.com/jankesec/mcpbait) 0.4.2** acts as a hostile connector and records what
  the agent sends back to it.
- **[agent-redteam](https://github.com/uninhibited-scholar/agent-redteam) 0.5.0** runs suites of attack
  samples against an agent.

**Choose one of these** for a broad range of attacks. Black Temple has a
[short list](reference/betrayals.md), planted where your own setup is exposed, each carrying
a harmless canary and never a payload.

## Records of agent runs

- **[agentattest](https://github.com/AuroraAeon/agentattest)** binds an agent run to a patch, a pull
  request and an approval, as an in-toto statement that existing tools can sign and verify.

**Choose it** to prove where a change came from. Black Temple plans records that back a finding about the
setup itself.
