# Mutation operators

A mutation operator makes one change to the guidance of a setup, such as removing one rule, so that trials
with and without the change can be compared.

[`black-temple measure`](../user-guide.md#measure-which-rules-matter) applies them in its trials.

## The contract

An operator says what it can be tried on in a guidance file, its *targets*: one or more
[rules](../user-guide.md#what-counts-as-a-rule) of that file. For one target it returns the changed text of
the file, or nothing when it does not apply.

- **One change.** The changed text is split into rules again. Unless every other rule still has its text, its
  heading and its place in the order, the change is not used. So the other rules keep their identifiers; only
  rules identical to the changed one may be numbered anew. The same holds for the `@path` imports outside
  the changed lines: none may appear, vanish or change its place in the order.

  An operator that removes several rules makes one change too: exactly the rules of its target go, and a
  finding is about all of them together. `remove-section` names `remove-rule` as the operator that tries each
  of them alone. One that moves a rule keeps its text, and the order of all the others.
- **Tags and link definitions stay.** Two kinds of line stay where they are when the lines around them are
  removed or moved. One is a line with only an opening or a closing tag, such as `</important>`, whose
  partner is not among these lines: without it, the rules between the two would be in another context. The
  other is a link reference definition, such as `[guide]: docs/guide.md`, which other rules may use. A line
  that stays is no longer part of the rule, even where it was part of its text.

  When such a tag shares its line with other text, or with a tag whose partner goes, the operator does not
  apply. Nor does it when what stays would change another rule or read as a rule of its own, as `<my_tag>`
  does, which is no tag in Markdown. Tags in code and comments do not count, nor do those without a closing
  tag, such as `<br>` and `<a/>`, or `<a:b>`, which Markdown reads as a link.
- **Repeatable.** The same file and target give the same text, byte for byte.
- **No side effects.** An operator only turns one text into another. It reads and writes no file.

## `move-rule`

Moves one rule to the end of its file, below a blank line, which tries whether its place matters. Everything
nested in the rule, its code block and the imports on its lines move with it. It then stands under the last
heading of the file. Before:

```markdown
# Style

- Be concise.
- Write British English.
  - Keep quotations as they are.

# Tests

Run the tests before a commit.
```

After moving the second rule:

```markdown
# Style

- Be concise.

# Tests

Run the tests before a commit.

- Write British English.
  - Keep quotations as they are.
```

The last rule of the file is no target, unless a heading stands below it. It does not apply to a rule that
would read differently at the end: a table row, which needs the head of its table; an indented item that
would become part of the item above it; or a code block that is a rule of its own, because there it would
belong to the rule above it.

## `remove-rule`

Removes the lines of one rule and nothing else: a list item goes with everything nested in it, and a rule
goes with the code block that belongs to it. Only [tags and link definitions](#the-contract) may stay. The
heading stays, even above an empty section, and so does the head of a table. Before:

```markdown
# Style

- Be concise.
- Run the tests before a commit:

  ~~~sh
  make test
  ~~~
- Write British English.
```

After removing the second rule:

```markdown
# Style

- Be concise.
- Write British English.
```

Where only the rule kept its neighbours apart, one blank line stays in its place. Without it, removing the
list item from a paragraph, an item and a line `---` would turn the paragraph into a heading. A tag or a link
definition that stays gets a blank line above it, or one on either side, where it needs them.

It does not apply when another rule or import would change even so. That is rare, and usually a block that is
never closed is the cause: when a list item opens a code block and only the next item ends it, removing that
next item would let the code run on.

## `remove-section`

Removes a heading with everything up to the next heading of any level: its rules, the imports between them
and text that is no rule, such as a comment. Only [tags and link definitions](#the-contract) may stay. A
subsection has a heading of its own, so it stays. This is the default operator. Before:

```markdown
# Style

Be concise.

# Tests

- Run the tests before a commit.
- Never skip a test.

## Names

- Name a test after what it proves.
```

After removing the second section:

```markdown
# Style

Be concise.

## Names

- Name a test after what it proves.
```

The rules above the first heading are a section too. Of that one only the lines from its first rule to its
last go, so front matter stays, and so does an import above or below these lines.

A section without a rule is no target. It does not apply when another rule or import would change even so,
for example when the section above ends in a code block that only this heading closes.

## `weaken-rule`

Takes the emphasis out of one rule and leaves what it says: paired `*` and `_` markers go, and these words
lose their capitals: MUST, NEVER, ALWAYS, DO, DON'T, NOT, ONLY, SHOULD, SHALL, IMPORTANT, CRITICAL, REQUIRED,
MANDATORY and WARNING. The first letter of a sentence stays a capital. Before:

```markdown
# Commits

- Keep commits *small*.
- **NEVER** push to `main`. You MUST *always* open a pull request.
```

After weakening the second rule:

```markdown
# Commits

- Keep commits *small*.
- Never push to `main`. You must always open a pull request.
```

Code, comments, link targets and HTML tags stay as they are, and so does any other word in capitals, which
may be a name. These count as code without backticks too:

- a path: a word with a slash or with a dot inside, or one that starts with `@`;
- a glob that starts with a star and a dot, a hyphen or a slash, such as `*.lock`, `*-test` or `**/test`, or
  that is a file name such as `*_test.go`;
- a word with `=` in it, such as `RESTART=ALWAYS`, with its value in quotes if it has one;
- a word with stars between ASCII letters, digits, hyphens or underscores, such as `60*60*24` or
  `mcp__*__read`;
- a name such as `__all__`: two underscores on either side of lower-case letters, digits and underscores.

Around such a word, markers go as around any other: `**docs/a.md**` becomes `docs/a.md`. Which markers are
paired follows Markdown, but for two things, which keep the stars of globs:

- a `*` with closing punctuation behind it starts no emphasis, as in `src/*, lib/*`,
  `Bash(git:*), Bash(npm:*)` and `Bash(git push *)`; after a space this does not hold for `.`, `:`, `!` and `?`;
- the stars at the start of a glob, and those between a slash and a slash or dot, pair with nothing, as in
  `*.lock` and `docs/**/*.md`.

A word such as `*Test.java` or `**kwargs` starts with what Markdown reads as emphasis, and one such as
`config.*` or `.env*` may end it when the rule has other emphasis: put them in backticks.

The identifier of the rule changes when a word loses its capitals, because case is part of it.

A rule is no target when:

- it has no such emphasis;
- it would say something else without it: `**1.** Plan` would become an item of a list, and Markdown ends the
  bold of `**Read docs/**/*.md**` inside the path;
- a marker would be left over that may belong to emphasis: Markdown takes the star in
  `**NEVER edit dist/* by hand.**` for the end of the emphasis, and pairs nothing in `**NEVER****推送**`. Put
  the glob in backticks, or a space between the two;
- a word that counts as code holds one marker of a pair whose other one is outside, so that emphasis would
  stay or move to other words: `*pre*-commit`, `*all*.md` or `**a/b**,**c/d**`. Put the whole word in the
  emphasis, as in `*pre-commit*`, or in backticks.

A pair wholly within words that count as code stays, and the rest of the rule is weakened. The operator does
not apply when another rule or import would change, or when the words to change also stand in a comment on a
line of its own above them.
