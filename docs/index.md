# Project Black Temple

**Assurance for AI agent setups.** Find out which of your instructions an agent follows, whether
your setup survives a betrayal, and prove the answer with a record anyone can verify.

```{note}
Project Black Temple is in development; no feature has shipped yet. The plan is in the repository's
`ROADMAP.md`.
```

The setup under test is never changed: every trial runs in a disposable copy and is bounded by a
timeout. A planted attack carries a harmless canary, never a payload, and a secret is never shown or
recorded.

```{toctree}
:maxdepth: 2

user-guide
compatibility
reference/experiment-file
reference/record-format
reference/report-schema
reference/api/black_temple/index
```

Project Black Temple is an independent open source project, named after the legendary raid as an
homage. It is not affiliated with or endorsed by Blizzard Entertainment, and it has nothing to do
with World of Warcraft.
