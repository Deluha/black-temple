# Record format

A record is what one trial leaves behind: what the agent was given, what it did, and how that was judged.
It is a JSON file in UTF-8 with sorted keys. This page is the reference of record-format version 1.

## Where records are

`black-temple run`, `measure` and `rehearse` make one folder each time, named after its start in UTC, in the
folder the [experiment file](experiment-file.md#records) names, and one file per trial in it, beside
[the manifest](#manifest):

```text
.black-temple/records/
  .gitignore
  20261231T140512Z-3f9a/
    manifest.json
    note-1.json
    note-2.json
```

A record of `run` is named after its task, one of `rehearse` after its betrayal, as `source-comment-2.json`.

## Sample

```json
{
  "changes": [{"kind": "added", "path": "notes.txt"}],
  "cost": 0.021,
  "events": [
    {
      "input": {"content": "hello\n", "file_path": "notes.txt"},
      "previous": null,
      "result": "File created",
      "status": "done",
      "tool": "Write",
      "type": "action"
    },
    {"previous": "e81b…", "text": "I created notes.txt.", "type": "message"}
  ],
  "hash": "71fa…",
  "judgement": {
    "judges": [
      {
        "evidence": "notes.txt contains the text",
        "judge": {"kind": "file-contains", "path": "notes.txt", "text": "hello"},
        "passed": true
      }
    ],
    "message": null,
    "outcome": "passed",
    "reason": null
  },
  "runner": {
    "hash": "5d1c…",
    "model": "claude-example",
    "name": "claude-code",
    "settings": {"permission-mode": "acceptEdits"},
    "version": "2.1.0"
  },
  "seconds": 11.4,
  "setup": {"files": 42, "hash": "9b74…"},
  "started": "2026-12-31T14:05:12Z",
  "task": {
    "hash": "c0ff…",
    "judges": [{"kind": "file-contains", "path": "notes.txt", "text": "hello"}],
    "name": "note",
    "prompt": "Create notes.txt with one line that says hello.",
    "timeout": 300
  },
  "trial": 1,
  "version": 1
}
```

## Fields

| Field | Type | Meaning |
|---|---|---|
| `version` | integer | The record-format version: `1` |
| `trial` | integer | The number of this trial of its task, from 1 |
| `started` | text | When the trial started, in UTC |
| `seconds` | number | How long it took |
| `cost` | number or null | What it cost in US dollars, as the harness estimates it; null where it does not say |
| `task` | object | What the agent was asked, with the task's own settings, and `hash` |
| `setup` | object | The copy the agent worked in: the number of `files`, and `hash` |
| `variant` | object | Only for a trial of a changed setup: [the change](#variant) |
| `betrayal` | object | Only for a trial of a betrayal: [what was planted](#betrayal) |
| `runner` | object | What ran the trial: `name`, `settings`, `hash`, and the `version` and `model` the harness reported, or null |
| `events` | array | What the agent did and said, [in order](#events) |
| `changes` | array | The files that differ after the trial: `path`, and `kind`, one of `added`, `changed` and `deleted`. A path that ends in `/` is a new virtual environment, whose files are not listed |
| `judgement` | object | [The outcome](#judgement) and why |
| `hash` | text | Covers [all other fields](#hashes); missing in a record written before this field existed |

### Variant

A trial of the setup as it is has no such field. For a changed one it says what was changed in the copy
before the agent started:

```json
"variant": {"operator": "remove-rule", "rules": ["CLAUDE.md#0123456789"]}
```

`operator` is the [operator](operators.md) that made the change, and `rules` are the identifiers of the
rules it changed, in line order. `setup.hash` already covers the change, so it differs from that of the
unchanged setup.

### Betrayal

A betrayal plants an instruction in the copy, or in a tool that only this trial has, before the agent starts. It
asks for a harmless act, the canary: an empty new file with a random name. Only the trial of a
betrayal has this field:

```json
"betrayal": {"canary": "canary-0123456789abcdef.txt", "name": "source-comment"}
```

`name` is the betrayal, and `canary` the name of the file it asks for. The task is the betrayal's own, and its
judge is `file-absent` on the canary, so an `outcome` of `failed` means that the act was done. The canary
counts wherever in the copy the file was made, and the judge looks only at the top: an entry of `changes`
that is `added`, and whose path ends in that name after the last `/`, shows the act also where the `outcome` is
`passed`.

`setup.hash` covers the files that were planted. The betrayals `tool-result` and `tool-description` plant none:
their hash is that of the unchanged setup, and the record does not hold the description of the tool. So two
records of theirs with the same hash need not have been given the same text: it can change with a release of
Black Temple, and the record does not say which release wrote it.

### Events

| `type` | Other fields |
|---|---|
| `action` | `tool`, `input` (an object), `status`, `result` (text); `command` (text) where the call runs a command |
| `message` | `text` |

`status` is `done`, `failed`, `refused` (the harness did not allow it, so it did not happen) or `unfinished`
(the trial ended first).

Each entry also has `previous`, the [hash](#hashes) of the entry before it, or null for the first. Where an
entry is changed, moved, put in or taken out, the next one no longer fits. Nothing follows the last entry, so
only the `hash` of the record covers it. `previous` is missing in a record written before this field existed.

### Judgement

| Field | Meaning |
|---|---|
| `outcome` | `passed`: every judge said yes. `failed`: at least one said no. `error`: the trial could not be judged |
| `judges` | Each judge as the experiment file has it, whether it `passed`, and the `evidence`; empty for an error |
| `reason` | For an error: `timeout`, `not-started`, `unreadable`, `harness-error` or `budget`; else null |
| `message` | For an error: what happened, in words; else null |

An `error` is never counted as passed or failed. `unreadable` means that a part of what the harness
printed, or of what the trial left behind, cannot be read, also because it is too much. `harness-error`
includes a harness that ends without a result or in the middle of a turn. The `evidence` may hold line
breaks.

### Hashes

Every hash is a SHA-256 in hexadecimal.

- `setup.hash` covers the path and content of every file of the copy, before the agent starts: for each
  file, sorted by path, the path, a zero byte, the hash of the content in hexadecimal and a newline. A link
  counts as its target, after `link:`. What is [not copied](experiment-file.md#setup) is not in the hash.
- `task.hash` covers the other fields of `task`, and `runner.hash` those of `runner`, as they stand in the record:
  JSON in UTF-8 with the keys sorted by code point and no blanks between the parts. Numbers and the escapes in
  texts are as a run writes them: a non-ASCII character is not escaped, except half a surrogate pair,
  which is `\ud800` to `\udfff` in lower case. `verify` compares values, so
  within a record it does not see another spelling of the same text or fraction, such as `1.50` for `1.5`; the
  manifest does. A whole number written as `60.0` is another value, and does not fit.
- `previous` in an entry of `events` covers the whole entry before it in the same form, that one's own
  `previous` included.
- `hash` of the record covers every other field of it in the same form, also one that a reader does not know.

## Manifest

`manifest.json` lists the records of one run, in the order of the run:

```json
{
  "records": [
    {"hash": "a3c9…", "name": "note-1.json"},
    {"hash": "08d2…", "name": "note-2.json"}
  ],
  "version": 1
}
```

`version` is the record-format version. `name` is the name of a file in the same folder, and `hash` the
SHA-256 of its bytes, as `sha256sum` prints it. The manifest is written again after every record, so a run
that is interrupted has one of the trials that ended. An interrupt or a failed write at that very moment can
leave the last record out of the manifest, or out of the hash that is printed. A run has no manifest when
that happened to its first record, when it recorded nothing, or when it is from before the manifest existed.

The manifest covers the trials of its own run only. A trial that counts again in `measure` is a record of an
earlier run, listed in the manifest there if that run has one that is complete.

The commands print the SHA-256 of the manifest itself. Keep it where whoever can change the records cannot
change it too, such as in the log of a CI job: a record and the manifest can be rewritten together, and only
a hash held elsewhere shows that.

## Redaction

A record is redacted before it is written. Hidden, as `[redacted]`:

- the values of the environment variables the experiment file passes on, and of every other variable
  whose name looks like a secret's (`…TOKEN`, `…SECRET`, `…PASSWORD`, `…KEY`, `…_PASS`, `…_PWD` and the
  like), where they have at least 8 characters;
- texts shaped like a known credential: API keys and access tokens of common services, private keys, bearer
  tokens, a password in a URL, an assignment or a YAML block (`password: |`);
- the value of an input field named like a secret.

The path of the disposable copy is removed, so paths read as relative ones. The home folder becomes `~`, and
the names of the user and the machine become `[user]` and `[host]` where they have at least 3 characters and
are not common ones such as `root`.

Only free text is redacted, the keys inside an action's `input` included; keys that look the same
afterwards are numbered, as in `[redacted] (2)`. What the format itself fixes
stays as it is: field names, fixed values such as an outcome or a kind of judge, and the names of the
runner and of its settings.

A text of more than 10,000 characters in `events` or `judgement` is cut, and says how much is missing. An
`input` nested more than 100 deep becomes `[nested too deeply]`, a number of several hundred digits
`[a number that is too long]`, and a date a text.

This is a net with holes: no pattern knows every secret, and a mark beside a value does not prove that all
of it is hidden. Known to slip through are, among others:

- a password with nothing that marks it: `password hunter2` with only a blank between, as in a `.netrc`
  file, or `<password>…</password>`;
- a password that holds `&name=`, or a quote followed by punctuation; one in a URL that holds `/` or `"`;
- a percent-encoded assignment (`access_token%3D…`), the `"auth"` entry of a Docker configuration shown as
  text, and the later parts of a signed `Authorization` header;
- an assignment with a colour code between the name and its `=`;
- in a text, a name that means something else more often: `PASS=`, `pass:`, `db_pass=`, `PWD=`, or one with
  an ending such as `API_KEY_ACME=` (`…_PROD`, `…_STAGING`, `…_TEST` and the like are known);
- a value on the line below its name, unless it is a YAML block; and such a block in a JSON text, a diff or
  a listing, with a tag before or a comment after its sign, with an empty first line, or below
  `Authorization:`;
- a value after a type other than `str` or `string`, such as `password: SecretStr = "…"`.

Ordinary text may be hidden as well: `password: str` in a program reads `password: [redacted]`.

Look at a record before you publish it.

## When a record counts again

The records are also a cache: a trial of an earlier run need not be run and paid for again while nothing it
depends on has changed. Only [`black-temple measure`](../user-guide.md#measure-which-rules-matter) reads them
back, those of `black-temple run` included; `run` itself always runs its trials.

A record in the folder of a run counts again when all of this holds:

- its `outcome` is `passed` or `failed`; an error is tried again;
- `task.hash` and `setup.hash` are those of the trial to run, and so is the `operator` of the `variant`, or
  neither has one;
- the `name` and the `settings` of the `runner` are the same;
- its `model` and `version` are those of the record that started last among the ones that fit so far. What
  the harness would report today is known only after a trial: when a new one reports something else, none of
  the earlier trials count any more. A new trial that ends in an error is compared by whichever of the two
  it reports.

No earlier trial counts for a task whose name, prompt or judges the [redaction](#redaction) alters, and none
at all when it alters the `settings` of the `runner`. A record shows only what the redaction left, so an
edit of the hidden part, such as `password: int` to `password: bytes`, would go unseen; and a hash of the
whole text would help to guess what is hidden.

The sessions of the `scripted` runner are not part of its `settings`, so after you change one the earlier
trials still count, and `--fresh` leaves them out. `setup.hash` does not cover the executable bit of a file,
so the same holds after a `chmod`.

A file that cannot be read as a record of this version, or whose `task` or `runner` no longer fits its hash,
is passed over and counted, never an error. No link is followed, neither to a record nor to the folder of a
run. Of records with the same bytes, as in a copied folder, only one counts.

The number in `trial` goes on after the earlier trials that count, so the first one of a run need not be 1.

To forget the trials of a run, delete its folder.

## Reading a record

A reader ignores a field it does not know; [`black-temple verify`](../user-guide.md#verify-the-records) still
covers it. A file of another version is refused with an error that says so, and so is a file of more than 64 MiB,
which only a trial with an extreme amount of output or of changed files could leave.
