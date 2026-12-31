# User guide

```{note}
This guide grows with each phase of the roadmap. Surveying a setup works today; writing an experiment
file, measuring the guidance, rehearsing betrayals, verifying a record and gating a pipeline on the
findings follow.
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
file.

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
| `-q`, `--quiet` | Print errors only, without colour, and nothing at all when there is none |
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
