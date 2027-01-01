"""The registry of runners: the only place that knows which there are."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from black_temple._betray.registry import BETRAYALS
from black_temple._runner.claude_code import ClaudeCodeRunner
from black_temple._runner.scripted import ScriptedRunner

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from black_temple._config import ExperimentFile
    from black_temple._fields import Table
    from black_temple._runner.contract import Runner

RUNNERS: Mapping[str, Callable[[Table], Runner]] = MappingProxyType(
    {
        ClaudeCodeRunner.name: ClaudeCodeRunner,
        ScriptedRunner.name: ScriptedRunner,
    }
)


def create_runner(experiment: ExperimentFile) -> Runner:
    """Return the runner an experiment file names, with its settings read.

    Raises:
        ExperimentError: There is no such runner, or its settings do not hold.
    """
    name = experiment.runner.choice("name", tuple(RUNNERS))
    runner = RUNNERS[name](experiment.runner)
    if isinstance(runner, ScriptedRunner):  # the one runner whose settings name tasks
        # A rehearsal asks under the name of the betrayal, and other commands read the same file.
        runner.expect_tasks({*BETRAYALS, *(task.name for task in experiment.tasks)})
    return runner
