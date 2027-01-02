# Tests

Every test lives here (hard rule R4). The rules for writing them are in
[qa-and-ci.md](../.claude/skills/black-temple-development/references/qa-and-ci.md#tests).

## Layout

| Path | Covers |
|---|---|
| `tests/test_<module>.py` | The package, one file per module it covers |
| `tests/test_properties.py` | Properties of the whole survey, over generated setups |
| `tests/test_docs.py` | The user guide: its tables that repeat a registry of the package, and its sample run; the page on GitHub Actions: its commands and the pins of its actions |
| `tests/data/` | Files the tests read, such as an event stream of Claude Code with made-up content |
| `tests/tools/` | The checkers, the verify command, the release-notes tool and the Claude Code hooks |
| `tests/conftest.py` | Shared configuration: the Hypothesis profiles, the fixtures of the hook tests, and those that build a setup (`root`, `write`, `link`) |

## Running

```bash
uv run pytest                          # the suite
uv run pytest -n auto                  # the suite, one worker per core
uv run python tools/verify.py          # the suite with coverage, plus the checkers, lint and types
HYPOTHESIS_PROFILE=ci uv run pytest    # the CI profile: derandomised, more examples
```

## Rules of thumb

- Tests import the installed package, never the checkout (`src/` layout); `ci-build` runs the suite
  against the built wheel.
- No network: sockets are disabled by `pytest-socket` for every test.
- No agent: a test never starts an agent harness or reaches a model. A trial is tested with the
  scripted runner, which replays a prepared session.
- A survey or a trial is tested against a setup the test builds under `tmp_path`, never against the
  repository or the machine the suite runs on.
- Warnings are errors. A test that needs a temporary file uses `tmp_path`.
