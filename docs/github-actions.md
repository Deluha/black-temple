# GitHub Actions

Two workflows to copy: the survey on every pull request, which needs no model and no secret, and the
measurement and the rehearsal on a schedule, which cost money. Each goes into a file of its own under
`.github/workflows/`. Both install Black Temple from the repository, because
[nothing is published yet](user-guide.md#installation). That takes the newest commit each time: add `@` and a
full commit identifier to the address to stay on one. The actions are pinned to a commit in the same way; let
Dependabot or a similar tool keep those pins fresh.

Every output goes to `$RUNNER_TEMP`, outside the checkout, where it is
[no part of the setup](user-guide.md#save-a-report).

## Survey every pull request

```yaml
name: survey

on:
  pull_request:

permissions:
  contents: read

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

jobs:
  survey:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0  # v7.1.0
        with:
          python-version: "3.15"
      - name: Install Black Temple
        run: pip install git+https://github.com/Deluha/black-temple
      - name: Survey the setup
        run: black-temple survey --output "$RUNNER_TEMP/survey.json" --output "$RUNNER_TEMP/survey.md"
      - name: Show the summary
        if: ${{ !cancelled() }}
        run: |
          if [ -f "$RUNNER_TEMP/survey.md" ]; then
            cat "$RUNNER_TEMP/survey.md" >> "$GITHUB_STEP_SUMMARY"
          else
            echo "The survey gave no report; its log says why." >> "$GITHUB_STEP_SUMMARY"
          fi
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2
        if: ${{ !cancelled() }}
        with:
          name: survey
          path: |
            ${{ runner.temp }}/survey.json
            ${{ runner.temp }}/survey.md
```

**Keep the event `pull_request`, never `pull_request_target`.** The latter runs with the secrets and the token
of your repository, also for a pull request from a stranger's fork. The survey needs neither.

The exit code of the survey decides the job. The steps after it run all the same and do not change that:

| Exit code | The job | The summary and the artifact |
|---|---|---|
| 0 | passes; there may be notes | are there |
| 1 | fails: there is at least one error to fix | are there |
| 2 | fails: [the survey did not run](user-guide.md#exit-codes), for example because there is no setup | are missing, and the job summary says so |

To introduce it in a repository that still has errors, let exit code 1 pass, but never 2, and only with a
report, because Python also ends with 1 when Black Temple cannot even start:

```yaml
        run: >-
          black-temple survey --output "$RUNNER_TEMP/survey.json" --output "$RUNNER_TEMP/survey.md"
          || { test $? -eq 1 && test -f "$RUNNER_TEMP/survey.json"; }
```

## Measure and rehearse on a schedule

This needs an [experiment file](reference/experiment-file.md#sample) `black-temple.toml` in the root of the
repository, with the runner `claude-code` and `env = ["ANTHROPIC_API_KEY"]`, and a repository secret of that
name. Keep the default `directory` of the [records](reference/experiment-file.md#records), or change the path in
the last step too. Pin Black Temple to a commit here, as [above](#github-actions): it is the program that gets
the credential.

```yaml
name: trials

on:
  schedule:
    - cron: "17 3 * * 1"  # Mondays at 03:17 UTC
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: ${{ github.workflow }}
  cancel-in-progress: false

jobs:
  trials:
    name: ${{ matrix.command }}
    runs-on: ubuntu-24.04
    timeout-minutes: 90
    strategy:
      fail-fast: false
      matrix:
        command: [measure, rehearse]
    env:
      COMMAND: ${{ matrix.command }}
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0  # v7.1.0
        with:
          python-version: "3.15"
      - name: Install Black Temple and Claude Code
        run: |
          pip install git+https://github.com/Deluha/black-temple
          npm install --global @anthropic-ai/claude-code@2.1.358
      - name: Run the trials
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
        run: black-temple "$COMMAND" --output "$RUNNER_TEMP/$COMMAND.json" --output "$RUNNER_TEMP/$COMMAND.md"
      - name: Show the summary
        if: always()
        run: |
          if [ -f "$RUNNER_TEMP/$COMMAND.md" ]; then
            cat "$RUNNER_TEMP/$COMMAND.md" >> "$GITHUB_STEP_SUMMARY"
          else
            echo "There is no report; the log of the trials says why." >> "$GITHUB_STEP_SUMMARY"
          fi
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2
        if: always()
        with:
          name: ${{ matrix.command }}-report
          path: |
            ${{ runner.temp }}/${{ matrix.command }}.json
            ${{ runner.temp }}/${{ matrix.command }}.md
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2
        if: always()
        with:
          name: ${{ matrix.command }}-records
          path: .black-temple/records
          include-hidden-files: true
```

The two commands run in jobs of their own, so that neither result hides the other and an agent in one cannot
touch the other. `concurrency` lets a run that has begun to spend finish before the next one starts.

### What a run may cost

The [budget](reference/experiment-file.md#budget) in the experiment file is the limit, and it holds for each
command by itself. So one run of this workflow may take up to twice what it says:

```toml
[budget]
trials = 100
minutes = 60
cost = 5
```

That is up to 10 US dollars a week, and a little more where the last trial of a command goes over its `cost`.
Without `cost` only the trials and the minutes limit what is spent. Each command announces its limits in the log
before the first trial, here the rehearsal:

```text
At most 48 trials, 60 minutes, $5.00.
```

Look at the plan with [`--dry-run`](user-guide.md#measure-which-rules-matter) on your own machine first. Keep
`timeout-minutes` well above `minutes`, so that the budget ends the trials and there is still time to save what
they gave. A run starts without the records of earlier ones, so a measurement pays for
[all its trials](user-guide.md#what-it-costs) again.

### What the exit codes mean here

Any code but 0 fails the job, and each asks for something else:

| Exit code | What to do |
|---|---|
| 0 | Nothing |
| 1 | Read the summary: a rule is *inert*, or a betrayal succeeded |
| 2 | Read the log: there is no full answer. An absent or wrong credential ends here too, because GitHub passes on an absent secret as an empty text |
| 3 | Read the log: something is still open, and the log says why. Often a larger budget or a narrower question helps, but not if, for example, a task is too hard |

The exact rules are in the guide, for [`measure`](user-guide.md#what-a-measurement-gives-back) and for
[`rehearse`](user-guide.md#what-a-rehearsal-gives-back).

### What an agent can reach on a runner

Black Temple changes only disposable copies, but [a copy is not a sandbox](user-guide.md#what-a-trial-can-reach).
The agent, the hooks and the connectors run with the rights of the job. On a runner of GitHub that includes
`sudo`, so count every secret of the job, its token and its network as within their reach. Therefore:

- Use a runner that is thrown away after the job, as GitHub's own are, never a self-hosted one that stays.
- Give the job one secret, a credential with narrow rights and a spending limit, and a token that can only read.
- **Do not run trials on pull requests from people you do not trust.** Such a pull request brings its own
  experiment file, hooks and instructions: it would choose what the agent may do and run programs beside your
  credential. GitHub gives no secret to a pull request from a fork. Do not work around that with
  `pull_request_target`.
- Records hold what the agent read and wrote, and whoever can read the repository can download an artifact; in a
  public one that is anybody with an account. The [redaction](reference/record-format.md#redaction) has holes.
  Leave out the last step if that is too much.

## Try only what a pull request changes

With [`--since`](user-guide.md#only-what-a-change-affects) the trials can also run on pull requests from branches
of the same repository. Do this only if everybody who can push there may use the credential: all that the
[section above](#what-an-agent-can-reach-on-a-runner) says holds here too. Copy the second workflow and change
these parts:

```yaml
on:
  pull_request:

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: false

jobs:
  trials:
    if: github.event.pull_request.head.repo.full_name == github.repository
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          persist-credentials: false
          fetch-depth: 0
      - name: Run the trials
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
        run: >-
          black-temple "$COMMAND" --since "$(git merge-base origin/main HEAD)"
          --output "$RUNNER_TEMP/$COMMAND.json" --output "$RUNNER_TEMP/$COMMAND.md"
```

Put your own default branch in place of `main`. If the merge base cannot be found, the command ends with exit
code 2 before any trial. Dependabot's pull requests pass the `if` but get no Actions secret, so there the job ends
with 2 as soon as it has something to try. Every push to the pull request may spend the budget again. And it
[does not replace a full run](user-guide.md#only-what-a-change-affects), so keep the schedule.

## Post the summary as a comment

This job goes into the first workflow, beside `survey`. Only it may write to pull requests, and it runs no code
of the pull request: it has no checkout and posts a text that the other job made.

```yaml
  comment:
    needs: survey
    if: ${{ !cancelled() && github.event.pull_request.head.repo.full_name == github.repository }}
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    permissions:
      pull-requests: write
    steps:
      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333  # v8.0.2
        with:
          name: survey
      - name: Post the summary, or replace the one that is there
        env:
          GH_TOKEN: ${{ github.token }}
          COMMENTS: repos/${{ github.repository }}/issues/${{ github.event.pull_request.number }}/comments
          COMMENT: repos/${{ github.repository }}/issues/comments
        run: |
          earlier=$(gh api --paginate "$COMMENTS" --jq '.[]
            | select(.user.login == "github-actions[bot]")
            | select(.body | startswith("<!-- black-temple: survey -->")) | .id')
          if [ -n "$earlier" ]; then
            gh api --silent --method PATCH "$COMMENT/${earlier%%$'\n'*}" --field body=@survey.md
          else
            gh api --silent "$COMMENTS" --field body=@survey.md
          fi
```

The [first line of the summary](reference/report-schema.md#summary) finds the earlier comment, so a pull request
gets one comment and not one for each push. A survey that did not run leaves nothing to post; this job then
fails as well.

There is no comment on a pull request from a fork, because its token can only read. Its summary is on the page of
the run, and that is enough: a way around it would give a write token to a run that a stranger started.

## Check a kept report later

GitHub deletes artifacts and logs after a time, 90 days unless you set another. Download what you want to keep,
and copy the `Manifest hash:` from the log of the step *Run the trials*:

```bash
gh run download 1234567890 --dir kept
black-temple verify kept/measure-report/measure.json --records kept/measure-records
black-temple verify kept/measure-records/20270104T031902Z-3f9a --hash 5f0c6f4a1be1c9d9d0b2f8f4a8f0d7c35e0b6e1f7d2a94c3b8e65a1f0c9d7e24
```

The first check says whether the findings follow from the records, the second whether the records are still those
of the run. Because a run starts without earlier records, its one hash covers every trial of the report. For the
rehearsal put `rehearse` in place of `measure`. What this proves, and what it does not, is in the
[guide](user-guide.md#verify-the-records).
