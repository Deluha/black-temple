# Checkers

What each guard under `tools/` parses and enforces. Their tests live in `tests/tools/`. Each
checker prints one line per violation (`path:line: CODE message`) and exits 1 if there is any.

Contents: [check_conventions.py](#check_conventionspy) ·
[check_guidance_integrity.py](#check_guidance_integritypy) · [check_docs_sync.py](#check_docs_syncpy) ·
[release_notes.py](#release_notespy) · [verify.py](#verifypy)

## check_conventions.py

Parses every Python file under `src/black_temple/` with `ast` (C5 walks the whole repository). Covers
only what `ruff` and `mypy` cannot express.

| Code | Rule | Source |
|---|---|---|
| C1 | No `print()` call and no `sys.stdout`, `sys.stderr`, `sys.__stdout__` or `sys.__stderr__` access (also through an alias of `sys`) outside `_console.py`. One exemption, from C1 alone: `_betray/connector.py`, a script the agent harness starts, which speaks its protocol over standard output and imports nothing of the package | R2 |
| C2 | A program is started only in `_exec.py`; a file is written, created, deleted or renamed only in `_output.py` and `_workspace.py`. Outside `_exec.py` (or a package `_exec/`): no import of `subprocess`, `pty`, `multiprocessing` or `webbrowser`; no call of a method named `kill`, `killpg`, `popen`, `fork`, `forkpty`, `startfile`, `posix_spawn*`, `exec*` or `spawn*`; no `os.system`. Outside `_output.py` and `_workspace.py` (or a package `_output/` or `_workspace/`): no import of `tempfile`; no call of a method named `chmod`, `chown`, `copyfile`, `copytree`, `extract`, `extractall`, `hardlink_to`, `lchmod`, `lchown`, `makedirs`, `mkdir`, `mkfifo`, `mknod`, `removedirs`, `rename`, `renames`, `rmdir`, `rmtree`, `symlink_to`, `touch`, `unlink`, `utime`, `write_bytes` or `write_text`, nor of `FileHandler` or its rotating, timed and watched variants; no `copy`, `copy2`, `link`, `move`, `remove`, `replace`, `symlink` or `truncate` called on `os` or `shutil`, and no `sqlite3.connect` (these names are too common to match on any receiver); no `open(…)`, `io.open(…)`, `os.fdopen(…)`, `path.open(…)`, `gzip.open(…)`, `bz2.open(…)`, `lzma.open(…)`, `tarfile.open(…)` or `ZipFile(…)` whose literal mode holds `w`, `a`, `x` or `+` (the compression after `:` or `\|` is not part of the mode). Importing a banned name from `os`, `shutil`, `sqlite3`, `logging` or `logging.handlers` is flagged like calling it | R3 |
| C3 | In every module of the package, with no exemption: no import of `socket`, `ssl`, `http.client`, `http.server`, `urllib.request`, `ftplib`, `smtplib`, `socketserver`, `xmlrpc`, `imaplib`, `poplib`, `nntplib`, `telnetlib`, `requests`, `httpx`, `aiohttp` or `urllib3`, also under `TYPE_CHECKING`. The package opens no connection; the agent harness that reaches a model is a program `_exec.py` starts | R5 |
| C4 | Every top-level module or package of `black_temple` is private (`_*`) unless it is `__init__.py`, `__main__.py` or an entry point declared in `pyproject.toml`; every function in an entry-point module or package is at most 40 lines | R8 |
| C5 | No `test_*.py`, `*_test.py` or `conftest.py` outside `tests/` (tracked and untracked files, ignored ones excluded) | R4 |
| C6 | A module-level name ending in `_VERSION` (including tuple targets and assignments inside module-level `if`, `try` and `with` blocks; reading one, as in `TABLE[RECORD_FORMAT_VERSION] = …`, is fine) is assigned only in `_versions.py`, which holds the three format versions | R1, R6 |
| C7 | `black_temple/__init__.py` declares `__all__` as a literal list; every name in it is defined or imported there and has a docstring where it is defined (an imported module counts as documented here; its own docstring is its module's business). Sorting is ruff's RUF022 | R8 |

C2 and C3 match names in the syntax tree. They do not see an aliased module (`import os as o`), a
mode or flags held in a variable (`os.open` with `O_WRONLY`), a dynamic import, a process started
through `asyncio` or `concurrent.futures`, a connection opened through `asyncio`, or a submodule
reached as an attribute (`import urllib`, then `urllib.request`). `Path.replace`, which renames a
file, cannot be told from `str.replace` and is not flagged. Nor are the less usual ways to write:
the classes behind the compressed opens (`GzipFile`, `BZ2File`, `LZMAFile`, `TarFile`),
`shutil.make_archive` and `shutil.unpack_archive`, `shelve.open` and `dbm.open`, and `logging.basicConfig(filename=…)`. Nor do
they see *where* an allowed module writes: that `_workspace.py` touches only the disposable copy,
never the setup under test, is left to its tests (R3). Three false positives remain: a path whose
whole name reads as a mode (`archive.open("wax")`), a method of another kind that shares a listed name
(`parser.extract()`), and an `open` with a `mode` that is not a file's (`dialog.open(mode="modal")`). Review covers what the names miss.

The entry points come from `[project.scripts]`; the checker
reads them from `pyproject.toml` rather than keeping its own list (R1).

## check_guidance_integrity.py

Parses the guidance Markdown: `CLAUDE.md` and every `.md` under `.claude/`. G1 also checks
`README.md`, `CONTRIBUTING.md`, `ROADMAP.md`, `SECURITY.md`, `CHANGELOG.md` and `tests/README.md`;
no other rule applies to those.

| Code | Rule |
|---|---|
| G1 | Every relative Markdown link resolves to a file inside the repository, and every `#anchor` to a heading in it (GitHub slug rules: code and link text kept, punctuation dropped, repeats numbered). Links inside code spans and fenced blocks are ignored |
| G2 | `CLAUDE.md` is at most 80 lines and 8 KiB |
| G3 | The skill's `SKILL.md` routing table has exactly one row per file under `references/`; links that leave the skill (to `docs/`, say) are allowed and are not routes |
| G4 | A rule in `.claude/rules/` has a `paths` list in its frontmatter and at most 6 non-blank body lines, each holding a link (pointer-only) |
| G5 | A command skill (every skill but the development skill) has `name` and `description` and at most 6 non-blank body lines, each holding a link |
| G6 | An agent in `.claude/agents/` declares `name`, `description`, `tools`, `model` and `effort`, and its `model` and `effort` match its row in [recipes.md](recipes.md#roles); `.claude/settings.json` parses and its `model` and `effortLevel` match the session's row |
| G7 | `evals/evals.json` exists and parses; every eval has a unique `id`, a `prompt`, and an `expect` that is either a file the routing table routes to or `ask-first: <item>`, where the item (up to any parenthesis) appears, as whole words, in the first column of the [ask-first table](conventions.md#ask-first) |

## check_docs_sync.py

Maps code areas to the docs that must change with them (R7):

| Area | Its docs |
|---|---|
| `src/black_temple/` | anything under `docs/`, and `CHANGELOG.md` |
| `tools/` | this file |
| `.github/workflows/`, `.pre-commit-config.yaml`, `.claude/hooks/` | [qa-and-ci.md](qa-and-ci.md) |

The package needs both: `docs/` says how it behaves now, the changelog tells a user what changed
between two versions, and a change that updates one easily forgets the other.

A doc changed anywhere in the checked set counts for the whole set, so in CI (`--range`, `--base`)
code and its doc may land in different commits of one pull request; the local commit-msg hook checks the staged files,
so there every doc is in the same commit. A line that is exactly `[skip-docs]` in a commit body waives
the check for that commit's files only.

| Mode | Checks | Used by |
|---|---|---|
| `--commit-msg <file>` | the staged files, with the message being written | the commit-msg hook |
| `--range <base>..<head>` | every commit in the range | `ci-docs-sync` |
| `--base <ref>` | the commits since the merge base with `<ref>`, plus uncommitted and untracked files | `verify` (against `origin/main`, else `main`; skipped when neither has a merge base with `HEAD`, as in a shallow clone) |

`ci-docs-sync` does not run on Dependabot's pull requests, which only move pins and the lockfile;
a skipped required check counts as passed.

Paths are read unquoted, so non-ASCII file names match their area. A git failure (an unknown ref, a
clone too shallow for the range) exits 2 with the reason instead of a traceback.

## release_notes.py

Not a checker but a release helper, run by `release.yml`. `release_notes.py <tag>` fails unless the
tag is `v` plus the version in `pyproject.toml` and `CHANGELOG.md` has a `## [<version>]` entry; a
pre-release without one (a `.devN` rehearsal) gets the `## [Unreleased]` section. It prints the
entry, which becomes the GitHub Release notes. Without a tag it checks the current version, as
`ci-build` does on every pull request. `--is-prerelease` only answers through its exit code.

## verify.py

Runs, in order: the three checkers, `ruff check`, `ruff format --check`, `mypy`, and
`coverage run -m pytest` followed by the coverage report with its threshold. The tests run in parallel.
Prints one table (row, result, seconds) and the output of every failing row. See
[qa-and-ci.md](qa-and-ci.md#verify).
