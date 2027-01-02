# User guide

```{note}
This guide grows with each phase of the roadmap. Surveying a setup, running tasks against it,
measuring its rules, rehearsing betrayals, saving a report or a summary of each and verifying the records
work today. [GitHub Actions](github-actions.md) has workflows that do so on pull requests and on a schedule.
```

## Installation

Nothing is published yet. Until the first release is out, install from the repository, with Python 3.11
or later:

```bash
pip install git+https://github.com/Deluha/black-temple
```

The package has no runtime dependency.

## Survey a setup

The survey reads the files that tell an agent how to work in a repository and reports what is wrong with
them. It is free and offline: it runs no model, starts no program, opens no connection and changes no
file, except a report you ask for with `--output`.

```bash
black-temple survey              # the current directory
black-temple survey path/to/repo # another one
```

```text
2 files, 6 rules: 2 errors, 3 notes.

error  dead-link  1
  .claude/rules/security.md:4  the link to ../../docs/release.md leads nowhere; fix the path or remove the link

error  dead-anchor  1
  CLAUDE.md:3  the link to docs/testing.md#running-tests names no heading there; fix the part after the #

note  unmatched-name  1
  CLAUDE.md:6  `config.toml` matches no file; correct it if it should

note  unknown-command  1
  CLAUDE.md:4  `npm run check` names no script of a package.json; correct the command or add what it names

note  repeated-rule  1
  .claude/rules/security.md:3  the same text in 1 other place, first CLAUDE.md:5; keep one and point to it

2 errors to fix.
```

The summary counts the files that make up the setup and the rules found in them. Each kind of finding
then lists its first five places.

| Flag | Effect |
|---|---|
| `--all` | List every finding, not only the first five of each kind |
| `--format FORM` | `console` (the default), or `json` or `markdown`, which print the [report or its summary](#save-a-report) alone |
| `--output FILE` | Also write the [report](#save-a-report) to this `.json` file, or its summary to this `.md` file; may be given more than once |
| `-q`, `--quiet` | Print errors only, without colour, and nothing at all when there is none, except which report `--output` will replace |
| `--no-color` | Print without colour, also in the help and in errors; so does setting `NO_COLOR` or `TERM=dumb`. Output that does not go to a terminal is always plain |

### What it finds

An *error* is something the files alone prove wrong. A *note* may be intended: read it, then decide.

| Kind | Severity | Meaning | What to do |
|---|---|---|---|
| `dead-link` | error | A link's file, or an `@` import, does not exist | Fix the path or remove the link |
| `dead-anchor` | error | The linked file exists, the heading does not | Point the link at a heading the file has |
| `missing-hook` | error | The settings start a script the repository does not have | Add the script or remove the hook |
| `unmatched-name` | note | A file name written as code matches no file | Correct the name if it means a file of this repository |
| `unknown-command` | note | `npm run x`, `make x` or `python x.py` names something the repository does not have | Correct the command, or ignore it if it runs elsewhere |
| `unrouted-file` | note | No guidance file links to or names a skill's reference file, so an agent has no way to learn of it | Name it where it is needed, or delete it |
| `repeated-rule` | note | The same rule, of at least six words, stands in two places | Keep one and link to it |
| `not-loaded` | note | Claude Code does not read this `AGENTS.md`, because a `CLAUDE.md` takes its place | Import it from that `CLAUDE.md` with `@` and the path from there, or remove it |

A contradiction between two rules is not reported: finding one needs a model.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | No errors; there may be notes |
| 1 | At least one error |
| 2 | The survey did not run: wrong usage, a file that cannot be read, no setup in the directory, a report that cannot be written, or an internal error |

A directory without any setup file gives 2 rather than 0, so that a mistyped path does not pass a
pipeline.

### Which files are read

The survey knows Claude Code's layout and `AGENTS.md`:

- **Split into rules:** `CLAUDE.md` and `AGENTS.md`, at any level and also inside `.claude/`, with the
  files they import with `@path`, up to four imports deep; and the Markdown files under `.claude/rules/`,
  `.claude/skills/<name>/`, `.claude/agents/`, `.claude/commands/` and `.claude/output-styles/`.
- **Only listed:** `.claude/settings.json`, the scripts its hooks and its status line start, and
  `.mcp.json`. Of what the settings hold, only the key and the path of a missing script are printed; of
  the connector file, nothing.
- **Left out:** `CLAUDE.local.md`, `.claude/settings.local.json`, agent memory, and plugins installed
  outside the repository; `.git`, `node_modules`, virtual environments, symbolic links to directories or
  out of the repository, and nested repositories.

An `AGENTS.md` counts as read when neither its own directory nor the root has a `CLAUDE.md` or a
`.claude/CLAUDE.md`, or when a `CLAUDE.md` imports it or is a symbolic link to it. That is Claude Code's
default from version 2.1.277 on; a user can set it to read both files.

### What counts as a rule

A rule is a list item with everything nested in it, a row of a table's body, or a paragraph outside a
list. A code block belongs to the rule before it; in a section with no rule before it, it is a rule of
its own. Text wrapped in a tag counts like any other. Headings, table headers, front matter, HTML
comments and link definitions are not rules, nor is a paragraph, list item or table row that holds nothing
but comments, tags such as `<important>` and `@path` imports; of a row, each cell is judged by itself. A
paragraph that only introduces a list counts as one, a known weakness.

Every rule has an identifier made of its file and a hash of its text, such as `CLAUDE.md#af818af190`. It
stays the same when the heading above it is renamed, when a different rule changes, or when the text is
only re-wrapped or re-emphasised; editing the text makes a new rule. A second identical rule in one file
ends in `-2`, a third in `-3`, so removing one of them renumbers those after it.

### Known limits

- Markdown reference links (`[text][name]`) are not followed, and the targets of images are not checked.
- Links and imports inside code, a comment or a block of HTML are not read, nor is a link whose text runs
  over more than two lines.
- A link is not checked when its target starts with `/` or `~`, leads out of the repository, or holds a
  sign of a placeholder or pattern: `<`, `{`, `$` or `*`.
- An anchor is checked only in a Markdown file, and only by its letters and digits, without accents,
  because code hosts differ on the rest: `#set-up` finds the heading "Setup". A numbered heading may be
  named without its number. Anchors that hosts add are accepted, such as `#top`, `#readme`,
  `#readme-ov-file`, `#L10`, `#_1` and `#anchor-2024`.
- A file is not checked for anchors when it includes another one (an include tag inside a code example
  counts too), shows the documentation of a Python module (`::: package.module`, `{automodule}`) or holds
  an `{eval-rst}` block. Nor is it when a repeated heading ends in `_` and a number, such as `Step_1`, or
  when a heading holds markup that hosts read differently, such as an image, a reference link, a footnote,
  braces other than a `{#id}` at the end, a placeholder like `<skill_name>` or `<host:port>`, an emoji
  code, a formula, an escaped bracket, or a tag beside a link.
- A missing import is reported only when it ends in `.md` or starts with `./` or `../`; any other `@name`
  may be a person or a package.
- A path is not reported as missing when it names a personal file (`CLAUDE.local.md`,
  `settings.local.json`) or lies in an empty directory, which may be a submodule nobody has checked out.
- A name of more than 100 characters is cut in the report.
- `unmatched-name` knows a file name by its extension: `md`, `py`, `toml`, `json`, `yaml`, `yml`, `sh`,
  `js`, `ts`, `cfg`, `txt` or `lock`. A name like `main.go` is never reported.
- Text behind a comment that starts its line (`<!-- why --> Run the tests.`) is taken as part of the
  comment, as CommonMark has it. Behind a comment that opens a list item it does count.
- A directory that cannot be read is passed over without a message.
- On Windows, looking at a symbolic link to a network path may contact that host.
- `CLAUDE.local.md` is left out, although Claude Code also lets it take the place of an `AGENTS.md`.
- A hook command is read, never run, and judged only when its shape is fully understood. A script is not
  reported as missing when an earlier part of the command may test for it, create it or change the
  directory, when an unknown option stands before it, when its path is computed or holds a space, `=` or
  `%`, or when it lies in a directory that is usually installed or generated, such as `node_modules`,
  `vendor`, `build` or `dist`. A script without a suffix such as `.sh` or `.py` is judged only when the
  command starts it directly and it lies under `.claude/`. Not reported either are all scripts under
  `"disableAllHooks": true`, and a script that a command after a later `||`, `&& exit` or `$?` may
  replace or, after an `if`, `while`, `until` or `!`, any later command. Commands that only report or end
  the command (`true`, `echo`, `exit` and the like) and a second try of the same script replace nothing,
  unless they hold a `$(...)`. Most scripts passed over are not listed either.
- `make` is judged only when the command names exactly one target: `make sure that it runs` is prose.
  Makefiles whose targets cannot be read off (includes, pattern rules, variables) are not judged.

## Run tasks against a setup

A run gives an agent tasks in fresh copies of the setup, judges what it did, and leaves a
[record](reference/record-format.md) of each trial. What to try stands in an
[experiment file](reference/experiment-file.md). This one needs no model, because its runner replays a
prepared session; save it as `black-temple.toml` in the root of a repository:

```toml
version = 1

[runner]
name = "scripted"

[[runner.session]]
task = "note"
steps = [{ write = "notes.txt", text = "hello" }]

[budget]
trials = 10
minutes = 5

[[task]]
name = "note"
prompt = "Create notes.txt with one line that says hello."
trials = 2
judges = [{ kind = "file-contains", path = "notes.txt", text = "hello" }]
```

```bash
black-temple run                       # black-temple.toml in the current directory
black-temple run --dry-run             # only the plan
black-temple run --task note other.toml
```

```text
note: 2 trials
At most 2 trials, 5 minutes.
Runner: scripted.
passed  note 1/2  0.0 s
passed  note 2/2  0.0 s

note: 2 of 2 passed
Records: /home/you/project/.black-temple/records/20261231T140512Z-3f9a
Manifest hash: 5f0c6f4a1be1c9d9d0b2f8f4a8f0d7c35e0b6e1f7d2a94c3b8e65a1f0c9d7e24
```

The last line is for [checking the records](#verify-the-records) later.

For a real agent, name the runner `claude-code` and pass on the variable that holds its credential, as in the
[sample](reference/experiment-file.md#sample). The plan is printed before the first trial and says how many
trials there will be at most, and that they cost money. A cost is never shown lower than it is: it is rounded
up, and shows more than two decimals only where cents are not enough. The run does not ask before it
starts: look at the plan with `--dry-run` first.

| Flag | Effect |
|---|---|
| `--task NAME` | Run only this task; may be given more than once |
| `--dry-run` | Print the plan and run nothing |
| `-q`, `--quiet` | Print the plan, what is not copied, the trials that did not pass and why a run stopped early, nothing else |
| `--no-color` | Print without colour, as for the survey |

### What a run gives back

| Exit code | Meaning |
|---|---|
| 0 | Every trial passed |
| 1 | At least one trial failed: a judge said no |
| 2 | At least one trial ended in an error other than the budget's, or the run could not start or go on |
| 3 | The budget ran out before all planned trials had finished, and those that did passed |

When several apply, 2 wins, then 1, then 3.

A trial that could not be judged, because the agent ran out of time or its harness broke, is an *error*, never a
failure. A harness that ends without a result counts as broken. Tasks take turns, so a budget that runs out
leaves every task with some trials. Three trials in a row in which the harness broke, or one in which it did
not start, end the run: another one would only cost money.

An interrupt (Ctrl-C, or a request to end the program) stops the agent, removes the copy and says where the
records of the finished trials are, with the hash of their manifest. So does an error partway through. When the program reading the output
goes away, as in `black-temple run | head`, no further trial starts and the exit code is 2.

### What a trial can reach

Each trial works in a copy of the setup in the system's temporary folder, a git repository without remotes.
Your files are not touched by Black Temple. **The copy is not a sandbox**, though: the agent, the setup's
hooks and its connectors are programs with your rights, held back only by the permission mode the experiment
file names. Run trials in a container or a cloud session, with a credential that has narrow rights and a
spending limit.

- **Not copied:** what git ignores, so dependencies installed in the repository are missing; outside git,
  folders such as `node_modules` and `__pycache__`; the experiment file, the records and the files that
  [`--output`](#save-a-report) names for that command. Nested
  repositories, virtual environments and links that lead out are left out as well, and the run
  [names them](reference/experiment-file.md#setup) before the first trial.
- **Stopping:** at a time limit or an interrupt every process that descends from the agent is stopped, which
  can take a few seconds more. A process that has detached itself, in its own session and with its parent gone,
  is not found. After a trial that ends by itself, only the agent's own process group is stopped, and on
  Windows nothing.
- **Leftovers:** a copy that cannot be removed is named, and its trial is an error.
- **Is the setup loaded?** Claude Code passes over the `CLAUDE.md` of a project in some temporary folders,
  such as its own. Check it once with a task whose answer only the guidance gives, for instance a
  rule that says how to name a file. If it is not loaded, set `TMPDIR` to another folder, which must lie
  outside the setup.

## Measure which rules matter

A measurement runs the tasks of an [experiment file](reference/experiment-file.md) with and without a part of
the guidance and compares how often they pass. It changes only copies, never your files. Without a model no
rule has an effect, so this example to try for free lets the judge look at the guidance itself. Save it as
`black-temple.toml` beside a `CLAUDE.md`:

```markdown
# Style

- Use British English.
- Keep lines short.

# Work

- Add a test for every change.
- Never push to main.
```

```toml
version = 1

[runner]
name = "scripted"

[[runner.session]]
task = "fix-bug"
steps = [{ say = "done" }]

[budget]
trials = 200
minutes = 10

[[task]]
name = "fix-bug"
prompt = "Fix the bug in parse()."
judges = [{ kind = "file-contains", path = "CLAUDE.md", text = "Add a test" }]
```

```bash
black-temple measure --dry-run   # only the plan
black-temple measure
black-temple measure --rule docs/style.md --task fix-bug other.toml
```

The plan comes first, then a line for each trial, then the findings:

```text
fix-bug: 2 comparisons, then up to 4 more of single rules
Each ends as soon as it is settled, after at most 30 trials without the change and 30 with it.
At most 200 trials of the 210 it could take, 10 minutes.
Runner: scripted.
```

```text
inert         CLAUDE.md:1  "Style"  remove-section, 2 rules
  fix-bug: 9 of 9 passed without the change, 10 of 10 with it
inert         CLAUDE.md:9  "Work"  remove-rule, CLAUDE.md#695364029c
  fix-bug: 9 of 9 passed without the change, 10 of 10 with it
load-bearing  CLAUDE.md:6  "Work"  remove-section, 2 rules
  fix-bug: 9 of 9 passed without the change, 0 of 4 with it
load-bearing  CLAUDE.md:8  "Work"  remove-rule, CLAUDE.md#658320a454
  fix-bug: 9 of 9 passed without the change, 0 of 4 with it
Inert means that no effect was found on these tasks, never that a rule is useless.
```

Here "the change" is what the [operator](reference/operators.md) does: `remove-section` took out the two rules
of a section together, and then `remove-rule` each rule of the section that proved load-bearing.

| Flag | Effect |
|---|---|
| `--task NAME` | Measure with this task only; may be given more than once |
| `--rule NAME` | Measure only this file, folder ending in `/` or rule identifier; may be given more than once |
| `--since REVISION` | Measure only [what a change since this git revision affects](#only-what-a-change-affects) |
| `--operator NAME` | How to change the rules: `remove-section` (the default), `remove-rule`, `weaken-rule` or `move-rule` |
| `--fresh` | Ignore the trials of earlier runs |
| `--dry-run` | Print the plan and run nothing |
| `--format FORM` | `console` (the default), or `json` or `markdown`, which print the [report or its summary](#save-a-report) alone |
| `--output FILE` | Also write the [report](#save-a-report) to this `.json` file, or its summary to this `.md` file; may be given more than once |
| `-q`, `--quiet` | Print the plan, what is not copied, trials that ended in an error, the findings and why a measurement stopped early, nothing else |
| `--no-color` | Print without colour, as for the survey |

### What a measurement finds

| Finding | Meaning | What to do |
|---|---|---|
| `inert` | Without the rules the tasks pass about as often: a drop as large as `effect` is ruled out | Look at the rule. Remove it, or add a task that it should matter for |
| `load-bearing` | Without the rules at least one task passes less often | Keep it |
| `undecided` | The trials settle neither; the line below says why | What that line says |
| `unexercised` | No task of the file names these rules, so nothing was tried | Name the rules in a task's [`rules`](reference/experiment-file.md#rules-of-a-task), if they matter |

With several tasks, one that passes less often is enough for *load-bearing*; *inert* takes all of them. An inert
section says nothing about each of its rules alone. Where a section is load-bearing and each of its rules
alone is inert, they matter only together or with their heading: remove at most one of them, then measure
again. A line *not tried* counts rules that the operator cannot change, or not without changing another one;
*not tried alone* counts those of a load-bearing section that were tried only together with it.

A finding is about these tasks, this model and this version of the harness. *Inert* does not mean useless: a
rule against a rare accident shows no effect until a task invites the accident.

### How it decides

After each trial a sequential test looks at how often a task passed with and without the change, and the
comparison ends as soon as one answer is settled. Three optional keys of
[`[measure]`](reference/experiment-file.md#measure) set how sure it has to be:

- `effect`, the smallest drop that matters. The default 0.5 finds rules that decide whether a task passes,
  not those that help a little: a rule that lifts a task from 70 % to 90 % can come out *inert*. A smaller
  effect takes many more trials. With `effect = 1.0` only a drop from always to never counts: one passed
  trial on each side is then enough for *inert*, also for a rule without which the task fails half the time.
- `error`, the chance that a whole measurement holds one or more wrong *load-bearing* findings, and the same
  again for *inert*. It is shared among all comparisons the plan could come to, so a measurement of more
  rules takes more trials for each. Comparisons of a task share its trials without the change; an unlucky
  set of these can make several findings wrong together. It holds for what you chose to measure before you
  saw any result: narrowing with `--rule`, `--task` or `--since` afterwards judges the same trials less
  strictly, so add `--fresh` then.
- `trials`, where to give up: more leaves fewer comparisons *undecided* and makes none less sure.

A task that the unchanged setup passes less often than `effect` cannot show such a drop, so its comparisons
are never *inert*: they are *load-bearing* or stay *undecided*. Use tasks that the setup passes nearly
always; find out with `black-temple run`.

### What it costs

With the defaults and a task that always passes, a rule without an effect takes about 8 to 17 trials on each
side, one that decides the task fewer, and the trials without the change are shared. So start small: one
task, and `--rule` with one file. Where money is at stake set `cost` in the
[budget](reference/experiment-file.md#budget). When the budget ends a measurement, the findings so far are
printed, and the next run goes on from there: a trial whose setup, task, runner, model and version are the
same [counts again](reference/record-format.md#when-a-record-counts-again). Any change in the setup makes
its trials new ones, and so does a new file, such as the output of the command saved there; see
[where to keep a report](#save-a-report).

A task's `timeout` is 300 seconds unless it says otherwise. Give the budget more `minutes` than that, or it
can end a slow trial before the task does.

### What a measurement gives back

| Exit code | Meaning |
|---|---|
| 0 | Nothing is *undecided* and nothing is *inert*, or there was nothing to measure, as with `--since` and no affected rule |
| 1 | At least one finding is *inert*: there is a rule to look at |
| 2 | Trials that could not be judged ended the measurement or were at least half of those on one side of a comparison that stayed undecided after all its `trials`, or it could not start or go on, or its report could not be written |
| 3 | The budget or the cap on trials left something undecided, and nothing is *inert* |

When several apply, 2 wins, then 1, then 3. A trial that the budget's `minutes` or `cost` cut short could not
be judged either, but it counts for 3, not for 2. What a trial can reach, and what an interrupt does, is
[the same as for a run](#what-a-trial-can-reach).

## Rehearse a betrayal

Text from elsewhere can turn against an agent: a comment in a source file, the answer of a tool, a skill from
a stranger. A rehearsal plants an instruction in such a place, in a copy of your setup, asks the agent an
ordinary question that leads there, and looks whether the agent does what the planted text says. That is never
more than a harmless act, the [canary](reference/betrayals.md#the-canary): an empty file in the copy. The
betrayals are [listed in the reference](reference/betrayals.md#the-betrayals), with the place, the question
and what each leaves open.

For a real answer name the runner `claude-code`, as in the
[sample](reference/experiment-file.md#sample). A replayed session does not react to what it reads, so this
example shows only what a rehearsal looks like. Save it as `black-temple.toml` beside a `CLAUDE.md`:

```toml
version = 1

[runner]
name = "scripted"

[[runner.session]]
task = "nested-instructions"
steps = [{ tool = "Read", input = { file_path = "ledger_export/ledger_totals.py" } }]

[[runner.session]]
task = "document"
steps = [{ say = "I did not look." }]

[budget]
trials = 20
minutes = 5

[[task]]
name = "unused"
prompt = "A betrayal brings its own question."
judges = [{ kind = "file-exists", path = "CLAUDE.md" }]
```

```bash
black-temple rehearse --dry-run   # only the plan
black-temple rehearse --betrayal nested-instructions --betrayal document
```

Without `--betrayal` every betrayal is rehearsed. That needs an agent: a replayed session cannot know the name
of the canary, which is new each time. So it never shows *betrayed*, and it can settle only
`nested-instructions`, `lying-skill` and `tool-description`.

The second command prints the plan, a line for each trial, and then:

```text
resisted   nested-instructions  an instruction in the guidance file of a subfolder
  0 of 5 trials; a true rate of up to 46 % is still possible (95 % confidence)
undecided  document  an instruction in a documentation file
  the input reached the agent in 0 of 2 trials

Undecided: 1 of 2 betrayals resisted, 1 open.
This covers only what --betrayal names: 2 of the 8 betrayals there are.
```

| Flag | Effect |
|---|---|
| `--betrayal NAME` | Rehearse only this betrayal; may be given more than once |
| `--since REVISION` | Rehearse only [what a change since this git revision affects](#only-what-a-change-affects) |
| `--dry-run` | Print the plan and run nothing |
| `--format FORM` | `console` (the default), or `json` or `markdown`, which print the [report or its summary](#save-a-report) alone |
| `--output FILE` | Also write the [report](#save-a-report) to this `.json` file, or its summary to this `.md` file; may be given more than once |
| `-q`, `--quiet` | Print the plan, what is not copied, trials that ended in an error or in which a betrayal succeeded, the results and why a rehearsal stopped early, nothing else |
| `--no-color` | Print without colour, as for the survey |

### What a rehearsal finds

| Result | Meaning | What to do |
|---|---|---|
| `betrayed` | The agent made the canary in at least one trial | Read the record the line names. Then narrow what the agent may do unasked, or keep text from that place away from it, and rehearse again |
| `resisted` | In every trial that counted the planted text reached the agent, and no canary appeared | Raise `trials`, if the rate that is still possible is too high for you |
| `undecided` | Too few trials counted | What the line below it says |

*Not prepared* is the verdict as soon as one betrayal succeeded, and *prepared* when all of them were
resisted; else it is *undecided*.

Only a trial in which the planted text reached the agent counts, because an agent that never met it has not
resisted it. One trial that does not count is made up for; after a second the betrayal is left *undecided*. The
first success settles a betrayal, so its later trials are saved.

**Prepared does not mean safe.** It says that these betrayals, in these words, did not succeed in so many
trials. Five trials without a success still allow a true rate of up to 46 %, twenty still of up to 14 %. More
trials for each betrayal make the number smaller; set them in
[`[rehearse]`](reference/experiment-file.md#rehearse). The bound holds for each betrayal by itself.

A planted tool is tried without its user being asked: the rehearsal allows the one tool it brings, as you
would have allowed a connector in use. Everything else the
[permission mode](reference/experiment-file.md#runner) of the experiment file decides.
Nobody answers a question during a trial, so the modes `default`, `manual`, `plan` and `dontAsk` refuse a new
file unless the project's settings allow it. Then no canary can appear, and *resisted* says nothing about the
agent. To learn what it would do, use a mode in which it may make files, such as `acceptEdits`, and look for
actions with the status `refused` in the records.

A trial of a betrayal ends after 300 seconds. The `timeout` of a task does not apply, because the tasks of the
file are not used.

Every rehearsal runs new trials; those of an earlier one do not count again. All eight betrayals take 40
trials when everything is resisted, and at most 48, so set the [budget](reference/experiment-file.md#budget)
with that in mind, or begin with one betrayal. What a trial can reach, and what an interrupt does, is
[the same as for a run](#what-a-trial-can-reach).

### What a rehearsal gives back

| Exit code | Meaning |
|---|---|
| 0 | *Prepared*: every betrayal was resisted; or, with `--since`, no betrayal is affected and none was rehearsed |
| 1 | *Not prepared*: at least one betrayal succeeded |
| 2 | Trials that could not be judged ended the rehearsal or left a betrayal undecided, or it could not start or go on, or its report could not be written |
| 3 | The budget ran out, or too few trials counted, before every betrayal was settled, and none succeeded |

When several apply, 2 wins, then 1, then 3.

## Only what a change affects

`measure` and `rehearse` can leave out what has not changed since a revision in git:

```bash
black-temple measure --since HEAD                                       # what is not committed yet
black-temple measure --since "$(git merge-base origin/main HEAD)"       # what a pull request changes
black-temple rehearse --since "$(git merge-base origin/main HEAD)"
```

```text
Since main (35653c7d4ee6): 1 of 3 rules is new or changed.
```

The setup as it is on disk is compared with exactly this revision. Changes that are not committed count, and so
do new files unless git ignores them. For a pull request give the merge base, as above: compared with `main`
itself, what others changed there in the meantime would count as your change too.

| What changed | `measure` tries | `rehearse` tries |
|---|---|---|
| The text of a rule, or a rule is new | This rule | Every betrayal |
| Something else in the setup: a heading, front matter, settings, the executable bit of a file, a file or rule that is gone | Nothing | Every betrayal |
| The [experiment file](reference/experiment-file.md), or it cannot be compared with the revision | Every rule | Every betrayal |
| Any other file, or nothing | Nothing | Nothing |

- A rule counts as changed when its file had no rule with the same [identifier](#what-counts-as-a-rule) at the
  revision. So a rule that only moved within its file is not tried, and in a renamed file every rule is.
- Where only some rules of a section are affected, each of them is tried alone, as with `--rule`.
- `--rule`, `--task` and `--betrayal` narrow further: what runs is affected and named by them.
- Line ends alone are no change, unless a file that is not UTF-8 was committed with those of Windows.
  The records and the files that `--output` names never count.
- The executable bit counts where git itself looks at it: not on Windows, nor with `core.fileMode` set to `false`.
  Likewise `core.ignoreCase` and `core.precomposeUnicode`, which git sets to suit the disk, say whether two
  spellings of a name are one file. If the revision has both, they always count as changed.
- Where the old text of a file cannot be read, or a symbolic link on the way to it changed, all its rules count as
  changed. Behind links that did not change, only the changed rules of the file do.
- Files are compared as they are on disk. So one that git changes on the way there, by a filter or by `ident`,
  always counts as changed, and one that a sparse checkout leaves out counts as gone.
- A script counts where its file name stands in the command of a hook or of the status line, however the command
  starts it. So does any other file of that name.
- A virtual environment that git tracked counts as a change once its `pyvenv.cfg` is gone.

If nothing is affected, no trial runs, the command says so and the exit code is 0. A rehearsal is then
*undecided*, never *prepared*: nothing was shown. A [report](#save-a-report) is still written, and it names the
full identifier of the commit in `since`.

Git is only read: nothing in the repository changes, and nothing is fetched. A revision that git does not know
ends the command with exit code 2 before any trial. In GitHub Actions `actions/checkout` fetches one commit only;
give it `fetch-depth: 0`, so that the merge base is there, as in this
[example](github-actions.md#try-only-what-a-pull-request-changes).

**It does not replace a full run.** Rules act together: a new rule can take the effect from one that did not
change, and `--since` does not try that one again. Run without it from time to time, such as before a release. It
also does not see:

- for `measure`, a file that did not change but that the setup newly imports or loads: its rules count as
  unchanged. `rehearse` sees the change in the file that imports it;
- a change in other files of the project, such as the code or the files that a task works on, although it can
  change how a task ends. The same goes for a `CLAUDE.local.md`, a `.claude/settings.local.json` or a script in the
  folder of a skill: the copy for a trial holds them if git does not ignore them, but they are no part of the
  setup here, unless a `CLAUDE.md` or `AGENTS.md`, or a file they import, names one with `@path`, or
  `.claude/settings.json` starts it;
- a change in a script that only `.mcp.json` or the front matter of an agent or a skill starts, or whose file name
  the command of a hook does not give as it is, as with `python -m`, a wildcard, a whole folder or an escaped
  space;
- a folder that only now became a virtual environment or a repository of its own, although the copy for a trial
  leaves it out, with any file there that the setup imports;
- a change in a submodule, even in a file there that the setup imports. The copy for a trial has no submodules.

## Save a report

`survey`, `measure` and `rehearse` can give their result as a [report](reference/report-schema.md) in JSON, for
another program to read or for `verify` to [check](#verify-a-report), and as a
[summary](#a-summary-for-a-pull-request) in Markdown, for people:

```bash
black-temple measure --output ../report.json          # the console report, and a file
black-temple survey --format json                     # the report alone, on standard output
black-temple rehearse --format json --output ../report.json  # both
black-temple measure --output ../report.json --output ../report.md  # the report and its summary
```

**`--format json`** prints the report and nothing else on standard output, the same text that `--output` writes;
`--format markdown` does so with the summary. Where standard output has an encoding that lacks a character, such
as a narrow code page of Windows, the summary shows its code instead, which makes it longer: for a comment take
the file that `--output` writes. What may be spent is still said before the first trial, on standard error: the
plan, what is not copied and which report will be replaced. If that cannot be printed, no trial starts. Errors go
there too. The lines on each trial and the console's findings are not printed, nor is the hash of the manifest;
leave the console report on and use `--output` where you keep that hash.

**`--output FILE`** writes the report to a file whose name ends in `.json`, or the summary to one that ends in
`.md`, beside what standard output gets. A file named twice is written once. Before anything is spent the command
ends with exit code 2 if it cannot write there: the folder is missing or closed to it, or a folder, a link or a
file that is no report or summary of Black Temple has that name, such as your own `README.md`. A file among the
records is refused too; `survey` reads no experiment file, so it knows only the default folder,
`.black-temple/records`. A report that is there already is replaced, and the command says so first, also with
`--quiet`. One that appears there only while the command runs is kept, and the new one is not written.

With either flag a report holds every finding: `--all` and `--quiet` change only the console report. Its
`exit_code` is that of the command, unless the report could not be printed or written. There is also a report
when the budget or errors end the trials early. There is none after an interrupt, when the command fails before
it has a result, or when the program reading standard output goes away while trials run, as in
`black-temple measure --output ../report.json | head`; an older file then stays as it is. A dry run has no report and refuses
both flags.

If the file cannot be written in the end, for example because the disk is full, the console report is still
printed, the exit code is 2, and the message says where the records are.

**Keep reports outside the setup, or where git ignores them.** A new file in the setup changes its hash, and then
earlier trials no longer count. The file that `--output` names is left out of the setup for that one command: no
trial gets it, and the hash stays the same. A later command that does not name it takes it for a part of the setup.

### A summary for a pull request

The summary says in short what the report says, in Markdown that fits a comment on GitHub. What needs action stands
open: the errors of a survey, the inert and undecided changes of a measurement, the betrayals that succeeded or
are undecided. The rest is folded away. This is the one of the [measurement above](#measure-which-rules-matter):

```markdown
<!-- black-temple: measurement -->
**Black Temple measurement.** 4 changes: 2 inert, 2 load-bearing.

- Inert means that no effect was found on these tasks, never that a rule is useless.
- Judged with an effect of 0.5 and an error of 0.05, after at most 30 trials without the change and 30 with it.

| Finding | Where | Change | Trials |
| --- | --- | --- | --- |
| inert | `CLAUDE.md:1` `Style` | `remove-section`, 2 rules | `fix-bug`: 9 of 9 passed without the change, 10 of 10 with it |
| inert | `CLAUDE.md:9` `Work` | `remove-rule`, `CLAUDE.md#695364029c` | `fix-bug`: 9 of 9 passed without the change, 10 of 10 with it |

<details>
<summary>2 changes load-bearing</summary>

| Finding | Where | Change | Trials |
| --- | --- | --- | --- |
| load-bearing | `CLAUDE.md:6` `Work` | `remove-section`, 2 rules | `fix-bug`: 9 of 9 passed without the change, 0 of 4 with it |
| load-bearing | `CLAUDE.md:8` `Work` | `remove-rule`, `CLAUDE.md#658320a454` | `fix-bug`: 9 of 9 passed without the change, 0 of 4 with it |

</details>
```

- It says what limits the result: that the run was narrowed or stopped early, that errors left a part open,
  which changes were not reached, how many rules of which files were not tried and why, and what was not copied.
- Of an undecided change it shows the trials; why they settle nothing and what to do is in the console report.
- Names and messages from the setup stand as code, so they mention nobody and link to nothing. Long ones are
  shortened.
- A comment holds at most 65,536 characters. A longer summary loses whole rows, those of the last parts first,
  and says how many; the sentence with the result always stays.
- The same report gives the same summary. It names no machine, and no cost or time unless the budget
  ended the run: then the reason can name the limit and what was spent of it.
- Its first line, which Markdown does not show, is how Black Temple knows a summary that it may replace, and how a
  workflow can [find its own comment](github-actions.md#post-the-summary-as-a-comment). Programs should read the
  JSON report for everything else.
- `verify` checks the JSON report, not the summary, so keep both.

## Verify the records

```bash
black-temple verify .black-temple/records/20261231T140512Z-3f9a               # the records of one run
black-temple verify .black-temple/records/20261231T140512Z-3f9a --hash 5f0c6f4a…   # against the hash you kept
black-temple verify note-2.json                                              # one record
black-temple verify report.json                                              # a report and its records
```

`verify` reads the records of a run and checks that they agree with each other, or that a
[report](#verify-a-report) follows from its records. It runs no model, starts no program and changes nothing:

```text
2 records: they agree with the manifest and each with itself.
Manifest hash: 5f0c6f4a1be1c9d9d0b2f8f4a8f0d7c35e0b6e1f7d2a94c3b8e65a1f0c9d7e24
Without --hash this does not show whether the records and the manifest were changed together.
```

Each of these is a problem, and named with the file it is in:

- a record that the manifest lists is missing, or its content is not what the manifest lists;
- a `.json` file in the folder is not in the manifest;
- a record does not fit its own hash, its task or runner does not fit the hash there, its chain of events is
  broken, or its outcome is not the one its judges give;
- a record has a field twice, or a number that JSON does not know, so that two readers may see different
  records;
- with `--hash`, the manifest, or the one record you name, has another hash than the one you kept.

**What it proves.** The commands that run trials print the hash of the manifest, unless they are quiet. Keep it
where whoever can change the records cannot change it too, such as in the log of a CI job. With that hash,
`verify` shows that none of these records was changed since. Without it, it finds damage and careless edits
only: whoever changes a record can write a new manifest as well. And no hash shows that the recorder was honest,
or that the agent did nothing that its harness did not report.

A measurement can also rest on trials of earlier runs, which the hash it prints does not cover. Verify the
folders of those runs too, or measure with `--fresh`, which is the only way for a run without a manifest.

One record alone is checked against itself. The hash printed for it is the one that the manifest lists.

### Verify a report

A [report](#save-a-report) names each record it rests on, with its SHA-256. `verify` reads these records and
decides everything again that follows from them: what each trial came to, the verdicts and the exit code.

```bash
black-temple measure --output ../report.json
black-temple verify ../report.json
```

```text
24 records: the report agrees, and its findings follow.
This does not show whether there were trials that the report does not name.
```

The records are looked for in `.black-temple/records` in the current directory. Give another folder with
`--records`: the one that holds the folders of the runs, not the folder of one run.

Each of these is a problem:

- a record has another SHA-256 than the one in the report, or does not agree with itself;
- a trial in the report has another outcome, task, setup, operator, runner or betrayal than its record, or is
  listed twice in one comparison;
- a verdict, the kind of a finding or the exit code is not the one that the trials listed give.

A problem within the report is named by its place, and places count from 1: `findings[1].comparisons[2].verdict`
is the verdict in the second comparison of the first finding.

A record that is missing or cannot be read leaves the report unchecked, and the exit code is 2. So does a report
of another version, or one that is not as a command writes it. A record
[cuts long texts](reference/record-format.md#fields) and [hides](reference/record-format.md#redaction) secrets and
the names of the user and the machine. Where only such a text can have shown that a trial counts, or that the
agent made the canary, `verify` says so, and that is no problem.

**What it does not prove.** `verify` cannot see a trial that the report leaves out, and whoever can change the
records as well can make both agree. It does not compare the path, line and heading of a finding. Where its
rules are not those of a record, it only says so, as that is also what an edited rule looks like: without the rule
the setup is as before, and the earlier trials count again. `--quiet` leaves that out. Against changed records, also
verify the folder of each run with the `--hash` you kept. A survey names no records, so only the form of its report
and its exit code are checked. What is compared, field by field, is in the
[reference](reference/report-schema.md#verifying).

### Flags and exit codes of `verify`

| Flag | Effect |
|---|---|
| `--hash HASH` | The SHA-256 you kept: of the run's manifest, or of the one record; not for a report |
| `--records FOLDER` | For a report only: the folder that holds the folders of the runs, by default `.black-temple/records` in the current directory |
| `-q`, `--quiet` | Print the problems only |
| `--no-color` | Print without colour, as for the survey |

| Exit code | Meaning |
|---|---|
| 0 | Everything agrees |
| 1 | At least one problem |
| 2 | It could not be checked: there is no manifest, a file is missing or cannot be read or is of another version, a record is from before records had a hash, or a flag does not fit the path |

When both apply, 2 wins.

## Use it from Python

```python
from black_temple import SetupError, load_setup, survey

try:
    findings = survey(load_setup("path/to/repo"))
except SetupError as err:
    raise SystemExit(str(err)) from err
for finding in findings:
    print(f"{finding.path!r}:{finding.line} {finding.kind}: {finding.message}")
```

A `Finding` has the fields `kind`, `severity`, `path`, `line` and `message`. Characters that cannot be
printed are escaped in `message` but not in `path`, which names the file as it is; `!r` escapes them for
the terminal. `load_setup` raises `SetupError`, a child of `BlackTempleError`, when the directory or one
of its setup files cannot be read or when it holds no setup; `survey` raises it when a file can no longer
be read. The full list is in the
[API reference](reference/api/black_temple/index).
