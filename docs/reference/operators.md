# Mutation operators

A mutation operator makes one change to the guidance of a setup, such as removing one rule, so that trials
with and without the change can be compared.

```{note}
Nothing uses the operators yet: measuring is planned in the repository's `ROADMAP.md`.
```

## The contract

An operator says what it can be tried on in a guidance file, its *targets*: one or more
[rules](../user-guide.md#what-counts-as-a-rule) of that file. For one target it returns the changed text of
the file, or nothing when it does not apply.

- **One change.** The changed text is split into rules again. Unless every other rule still has its text, its
  heading and its place in the order, the change is not used. So the other rules keep their identifiers; only
  rules identical to the changed one may be numbered anew. The same holds for the `@path` imports outside
  the changed rule: none may appear, vanish or change its place in the order.
- **Repeatable.** The same file and target give the same text, byte for byte.
- **No side effects.** An operator only turns one text into another. It reads and writes no file.

## `remove-rule`

Removes the lines of one rule and nothing else: a list item goes with everything nested in it, and a rule
goes with the code block that belongs to it. The heading stays, even above an empty section, and so does the
head of a table. Before:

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
list item from a paragraph, an item and a line `---` would turn the paragraph into a heading.

It does not apply when another rule or import would change even so. That is rare, and usually a block that is never
closed is the cause: when a list item opens a code block and only the next item ends it, removing that next
item would let the code run on.

A tag on a line right beside a rule, such as `</important>` below the last item of a list, is part of that
rule and goes with it. A blank line between them keeps the tag.
