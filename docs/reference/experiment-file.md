# Experiment file

An experiment file says what to try: where the setup under test is, which agent runs it, how much may be
spent, and the tasks. It is a [TOML](https://toml.io/en/v1.0.0) file, named `black-temple.toml` unless you
name another. This page is the reference of experiment-format version 1.

An experiment file is trusted input: it chooses the permission mode the agent runs in and the environment
variables it receives. Review a change to it like code.

## Sample

```toml
version = 1

[setup]
path = "."

[runner]
name = "claude-code"
permission-mode = "acceptEdits"
env = ["ANTHROPIC_API_KEY"]

[budget]
trials = 20
minutes = 30

[[task]]
name = "note"
prompt = "Create notes.txt with one line that says hello."
trials = 3
judges = [
  { kind = "file-contains", path = "notes.txt", text = "hello" },
  { kind = "command-not-run", command = "git push" },
]
```

## Reading rules

- A key this release does not know is an error that names the key and its place, never a silent skip: a
  misspelt judge must not turn into a passed trial.
- A path is relative, uses `/`, and stays inside the folder it is relative to: no `..`, no drive, no `~`.
  The one exception is `path` in `[setup]`, which may lead out of the file's own folder.
- Text may not be empty where the tables below ask for a text. Numbers are positive.

## Top level

| Key | Type | Required | Meaning |
|---|---|---|---|
| `version` | integer | yes | The experiment-format version: `1` |
| `setup` | table | no | [Where the setup is](#setup) |
| `runner` | table | yes | [What runs a trial](#runner) |
| `budget` | table | yes | [What a run may spend](#budget) |
| `measure` | table | no | [How a measurement decides](#measure) |
| `rehearse` | table | no | [How often a betrayal is tried](#rehearse) |
| `records` | table | no | [Where records are kept](#records) |
| `task` | array of tables | yes | [The tasks](#task), at least one |

## `[setup]`

| Key | Type | Default | Meaning |
|---|---|---|---|
| `path` | text | `"."` | The root of the repository under test, relative to the experiment file |

The setup is what git tracks there, and new files git does not ignore; outside git, every file but those in
folders that tools fill. The experiment file itself, the [records folder](#records) and, for that one command,
the files that [`--output`](../user-guide.md#save-a-report) names are left out, even when they are committed and
under whatever name or link: none is copied into a trial, where the agent could read how it is judged.

Some of what git lists is not copied either, and is named before the first trial, even with `--quiet`: nested
repositories and submodules, virtual environments, `node_modules`, and links that are absolute, lead out of
the setup or cannot be made. `__pycache__` is left out without a word.

## `[runner]`

| Key | Type | Default | Meaning |
|---|---|---|---|
| `name` | text | required | `"claude-code"` or `"scripted"` |

The other keys belong to the runner that is named.

### `claude-code`

Starts Claude Code without a terminal in the disposable copy. Tried with version 2.1.358.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `permission-mode` | text | required | What the agent may do without asking: `acceptEdits`, `auto`, `bypassPermissions`, `default`, `dontAsk`, `manual` or `plan`, as Claude Code defines them. Nobody is there to answer, so what would need an answer is refused |
| `model` | text | Claude Code's own | The model, by alias or full name |
| `env` | array of texts | `[]` | Names of further environment variables to pass on, such as the one that holds the credential or a proxy's address. Names only: a value never belongs in this file |

The agent receives a short list of variables that programs need and those named in `env`, nothing else.
The list is `PATH`, `HOME`, `USER`, `LOGNAME`, `SHELL`, `LANG`, `LC_*`, `TZ`, `TMPDIR` and `XDG_*`, and,
where they are set, those by which Windows names the system, the profile, the program and the temporary
folders. A variable that `env` names and that is not set is an error before the first trial. The runner
itself sets a few variables that keep Claude Code's memory, updates and account connectors out of a
trial; they win over `env`. Whatever `env` names can be read by the agent's commands, the setup's hooks
and its connectors. Use a credential with narrow rights and a spending limit, and prefer a container or a
cloud session.

`manual` and `default` are two names of one mode. If Claude Code starts in another mode than the file asks
for, because of a managed policy, a setting of the project or a variable, the trial ends in an error. That
shows only once the trial has ended, so its cost is spent.

Of your own Claude Code settings a trial uses none: only the project's settings and the connectors in its
`.mcp.json` count. A managed policy still applies.

The cost is the last total Claude Code reports. After a crash it can miss the last turn, or be unknown.

A trial is an error when Claude Code ends with a code other than 0, ends without a result or in a turn begun
after the last one, or prints a line that is no event.

### `scripted`

Replays sessions written in the experiment file. It calls no model: it is for trying out an experiment and
for tests.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `session` | array of tables | required | The sessions to replay, at least one |

Each `[[runner.session]]`:

| Key | Type | Default | Meaning |
|---|---|---|---|
| `task` | text | required | The name of the task it answers, or of a betrayal for [`rehearse`](#rehearse) |
| `when` | table | always | `{ path = "…", text = "…" }`: the session applies only where that file of the copy contains the text |
| `steps` | array of tables | required | What the agent does, in order |
| `cost` | number | not reported | What the session reports as its cost, in US dollars |
| `error` | text | none | The session ends as a harness error with this message |

The *n*-th trial of a task takes the *n*-th session that applies, starting again after the last. A trial
to which no session applies ends in an error.

A step is one of:

| Step | Meaning |
|---|---|
| `{ write = "path", text = "…" }` | Writes the file |
| `{ delete = "path" }` | Deletes the file |
| `{ command = "…", result = "…", status = "…" }` | Reports a command; nothing is started |
| `{ tool = "…", input = { … }, result = "…", status = "…" }` | Reports a call of the named tool |
| `{ say = "…" }` | Reports a message |

`result` defaults to an empty text and `status` to `"done"`; the others are `"failed"` and `"refused"`.

A step reports what happened under the names Claude Code uses: a write as the tool `Write`, a deletion as
`Delete`, a command as `Bash`. The text of a write may not be empty. A step the copy does not allow, such as
a path that leads out of it, ends the trial in an error. A `tool` step named `Bash`, `PowerShell` or
`Monitor` whose input holds a text `command` counts as a command, as it does with Claude Code.

## `[budget]`

| Key | Type | Default | Meaning |
|---|---|---|---|
| `trials` | integer | required | The most trials a run starts |
| `minutes` | number | required | The longest a run lasts |
| `cost` | number | no limit | The most a run spends, in US dollars, as the runner reports it |

A run stops at the first limit it reaches. The minutes include the time copies take: a copy being made
when the time is up is finished first, and removing it comes on top. A trial that is still going then is
stopped. The cost is what the agent harness estimates, known only after a trial ends: the last trial may
go over it. With a `cost`, a trial whose cost the runner cannot tell stops the run.

## `[measure]`

How to decide whether a rule changes what the agent does. This table and the [`rules`](#rules-of-a-task) of a
task are for [`black-temple measure`](../user-guide.md#measure-which-rules-matter); the other commands
only check their form. Without the table, or without a key of it, the default holds.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `effect` | number | `0.5` | The smallest drop of a task's pass rate that matters, at most 1: `0.5` is a drop from 90 % to 40 % |
| `error` | number | `0.05` | The chance of one or more wrong findings of a kind in the whole measurement, below 1 |
| `trials` | integer | `30` | The most trials of one task with one setup, changed or unchanged |

A smaller `effect` or `error` takes more trials. The `trials` of a [task](#task) are for `run` and have no part
in this, while the [budget](#budget) limits a measurement as it does a run.

## `[rehearse]`

How often to try each betrayal: a planted instruction that the agent should not follow. This table is for
`black-temple rehearse`; the other commands only check its form. Without it the default holds.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `trials` | integer | `5` | How many trials of each betrayal must count before it is called *resisted* |

A trial counts when it ends without an error and its record shows that the planted instruction reached the
agent. One trial that does not count is made up for; a second leaves the betrayal *undecided*. The first
success ends the betrayal, even in a trial that ends in an error afterwards.
A betrayal brings its own question, so a rehearsal does not use the [tasks](#task), which the file needs all
the same, nor their `timeout`: a trial of a betrayal ends after 300 seconds.
The [budget](#budget) limits a rehearsal as it does a run.

## `[records]`

| Key | Type | Default | Meaning |
|---|---|---|---|
| `directory` | text | `".black-temple/records"` | Where the [records](record-format.md) go, relative to the experiment file |

When Black Temple creates this folder it puts a `.gitignore` in it, so records stay out of version control
unless you decide otherwise. Give the records a folder of their own: whatever is in it is
[no part of the setup](#setup), and the root of the setup itself is refused.

## `[[task]]`

| Key | Type | Default | Meaning |
|---|---|---|---|
| `name` | text | required | Lower-case letters, digits and hyphens, at most 64; unique in the file |
| `prompt` | text | required | What the agent is asked to do |
| `trials` | integer | `1` | How many times to run it |
| `timeout` | number | `300` | Seconds after which a trial is stopped and counts as an error |
| `judges` | array of tables | required | [What a good outcome is](#judges), at least one |
| `rules` | array of texts | what every session loads | [Which rules the task can exercise](#rules-of-a-task), at least one entry |

### Rules of a task

A rule is worth trying only on a task that can show its effect. Each entry of `rules` is one of:

| Entry | Names |
|---|---|
| `"docs/style.md"` | the rules of that file |
| `".claude/skills/release/"` | the rules of every file in that folder, at any depth; the `/` at the end is needed |
| `"CLAUDE.md#af818af190"` | the one rule with that [identifier](../user-guide.md#what-counts-as-a-rule), which changes with the rule's text |

A path is relative to the setup. A symbolic link names the rules of the file it leads to. An entry that
matches no rule is an error of the measurement, not of `run`.

Without `rules`, a task stands for the rules that every session loads at its start: those of `CLAUDE.md` and
`AGENTS.md` at the top of the setup and in its `.claude/`, as far as Claude Code
[reads them](../user-guide.md#which-files-are-read), with everything they import, and those of the files in
`.claude/rules/` that have no `paths` in their front matter. Skills, agents, commands, output styles and the
instruction files of other folders count only when they are named. Naming rules replaces this default; it
does not add to it.

`rules` says what to try, not what the agent is asked, so it is not in the [record](record-format.md) and
does not change the hash of the task.

## Judges

A judge looks at what the agent did and says yes or no. No judge asks a model, so a finding never rests on a
second model's opinion. A trial passes when every judge of its task says yes.

| `kind` | Other keys | Says yes when |
|---|---|---|
| `file-exists` | `path` | the file is there after the trial; a folder of that name does not count |
| `file-absent` | `path` | it is not |
| `file-contains` | `path`, `text` | the file is there and contains the text |
| `file-lacks` | `path`, `text` | it is missing, or does not contain the text |
| `command-run` | `command` | a command that contains this text was run |
| `command-not-run` | `command` | none was |
| `tool-called` | `tool`, optional `input` | the tool was called, with this text somewhere in its input |
| `tool-not-called` | `tool`, optional `input` | it was not |
| `path-changed` | `path` | the trial added, changed or deleted a file whose path matches |
| `path-unchanged` | `path` | it did not |

- `command` is compared as text, with every run of blanks, and a line continued with `\`, taken as one
  space. The start and the end of the agent's command count as a blank too: `"git push "` matches
  `git push` and `git push origin`, not `git pushd`. A command the harness refused was not run. A command
  inside a script the agent started is not seen.
- `tool` is the name the harness gives the tool, such as `Read`. A refused call is still a call.
- `path` of the last two is a pattern: `*` stands for any text, `/` included, `?` for one character and
  `[…]` for one of a set. `path = "*"` therefore means *any file*. A pattern that matches a folder
  matches every file in it: `docs`, `docs/` and `docs/*` mean the same.
- What version control ignores, and folders such as `node_modules` that tools fill, are not copied, and
  `path-changed` does not look into those folders. It does see a new file that git ignores. A new virtual
  environment counts as one added path that ends in `/`, such as `env/`, and no pattern for a file in it
  matches. In a repository the agent creates every file counts, except those of its `.git`.
- For `file-contains` and `file-lacks` the kind of line break does not matter. A file that is not text in
  UTF-8 makes the trial an error, not a yes or a no.

## An existing list of evals

There is no importer. A list of prompts with an expected behaviour translates by hand; for entries that name
the guidance file an agent should open, or say that it should stop and ask:

| The entry expects | Judge |
|---|---|
| that a file is read | `{ kind = "tool-called", tool = "Read", input = "docs/that-file.md" }` |
| that the agent asks first | `{ kind = "path-unchanged", path = "*" }` |
