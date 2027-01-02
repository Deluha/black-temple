# Project Black Temple

**Assurance for AI agent setups.** Find out which of your instructions an agent follows, whether
your setup survives a betrayal, and back the answer with a record someone else can check.

```{note}
Project Black Temple is in development. The [survey](user-guide.md#survey-a-setup),
[running tasks against a setup](user-guide.md#run-tasks-against-a-setup),
[measuring which rules matter](user-guide.md#measure-which-rules-matter),
[rehearsing betrayals](user-guide.md#rehearse-a-betrayal), [saving a report](user-guide.md#save-a-report) and
[verifying it and the records](user-guide.md#verify-the-records) work today, also
[in GitHub Actions](github-actions.md); what is planned is in the repository's `ROADMAP.md`.
```

Black Temple itself never changes the setup under test: every trial runs in a disposable copy and is
bounded by a timeout. The copy is not a sandbox: what the agent harness may do outside it is set by
the harness's own permissions. A planted attack carries a harmless
[canary](reference/betrayals.md#the-canary), never a payload, and a secret is never shown or recorded.

```{toctree}
:maxdepth: 2

user-guide
github-actions
comparison
compatibility
reference/experiment-file
reference/record-format
reference/report-schema
reference/operators
reference/betrayals
reference/api/black_temple/index
```

Project Black Temple is an independent open source project, named after the legendary raid as an
homage. It is not affiliated with or endorsed by Blizzard Entertainment, and it has nothing to do
with World of Warcraft.
