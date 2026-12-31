"""The program runner: output, limits, what is stopped, and what an error says."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from black_temple import _exec
from black_temple._exec import Finished, ProgramError, minimal_environment, run_program

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    Popen = subprocess.Popen[bytes]

SECRET = "sk-hunter2"  # noqa: S105  # planted, to prove that no message repeats it
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX process groups")

# Starts a process that writes to a file for as long as it lives, and waits for its first beat.
BEAT = """
import subprocess, sys, time
from pathlib import Path
beat = Path("beat")
code = "import time\\nwhile True:\\n    open('beat', 'a').write('x')\\n    time.sleep(0.02)"
subprocess.Popen([sys.executable, "-c", code])
while not beat.exists() or not beat.stat().st_size:
    time.sleep(0.02)
print("started", flush=True)
"""
# The same in a session, and so a process group, of its own, as an agent harness starts commands.
BEAT_APART = BEAT.replace("code])", "code], start_new_session=True)")


def python(
    code: str, cwd: Path, *arguments: str, timeout: float = 60, stdin: str = "", **env: str
) -> Finished:
    return run_program(
        [sys.executable, "-c", code, *arguments],
        cwd=cwd,
        env={**minimal_environment(), **env},
        timeout=timeout,
        stdin=stdin,
    )


@pytest.fixture
def processes(monkeypatch: pytest.MonkeyPatch) -> list[Popen]:
    """Collect what is started, for a test that has to clean up after an interrupted call."""
    found = []
    start = _exec._start

    def started(command: Sequence[str], cwd: Path, env: Mapping[str, str]) -> Popen:
        found.append(start(command, cwd, env))
        return found[-1]

    monkeypatch.setattr(_exec, "_start", started)
    return found


def is_beating(folder: Path) -> bool:
    time.sleep(0.3)  # what was stopped may have been about to write
    size = (folder / "beat").stat().st_size
    time.sleep(0.5)
    return (folder / "beat").stat().st_size != size


def test_output_code_and_folder_are_reported(tmp_path: Path) -> None:
    code = "import os, sys; print(os.getcwd()); print('oops', file=sys.stderr); sys.exit(3)"
    done = python(code, tmp_path)
    assert Path(done.stdout.strip()).samefile(tmp_path)
    assert done.stderr.strip() == "oops"
    assert (done.code, done.timed_out, done.truncated) == (3, False, False)


def test_input_arrives_as_utf_8(tmp_path: Path) -> None:
    code = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
    text = "Wächter\n" * 50_000  # more than a pipe holds
    assert python(code, tmp_path, stdin=text).stdout == text


def test_a_program_that_does_not_read_its_input_is_no_error(tmp_path: Path) -> None:
    assert python("print('done')", tmp_path, stdin="x" * 1_000_000).stdout.strip() == "done"


def test_arguments_reach_the_program_as_they_are(tmp_path: Path) -> None:
    arguments = ["$HOME", "a b", "; exit 1", "*"]
    done = python("import sys; print('|'.join(sys.argv[1:]))", tmp_path, *arguments)
    assert done.stdout.strip() == "|".join(arguments)


def test_what_is_not_utf_8_is_replaced(tmp_path: Path) -> None:
    code = r"import sys; sys.stdout.buffer.write(b'a\xffb')"
    assert python(code, tmp_path).stdout == "a\ufffdb"


def test_long_output_is_cut_but_does_not_stop_the_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_exec, "_MAX_OUTPUT", 1000)
    done = python("import sys; sys.stdout.write('x' * 1_000_000); sys.exit(4)", tmp_path)
    assert (done.stdout, done.truncated, done.code) == ("x" * 1000, True, 4)


def test_output_of_exactly_the_limit_is_whole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_exec, "_MAX_OUTPUT", 1000)
    done = python("import sys; sys.stdout.write('x' * 1000)", tmp_path)
    assert (len(done.stdout), done.truncated) == (1000, False)


@pytest.mark.parametrize("beat", [BEAT, BEAT_APART])
def test_the_time_limit_stops_the_program_and_what_it_started(tmp_path: Path, beat: str) -> None:
    started = time.monotonic()
    done = python(beat + "time.sleep(60)", tmp_path, timeout=5)
    assert time.monotonic() - started < 30
    assert (done.code, done.timed_out) == (None, True)
    assert done.stdout.strip() == "started"  # what came before the limit is kept
    assert not is_beating(tmp_path)


@posix_only
@pytest.mark.parametrize("system", [sys.platform, "darwin"])  # each lists processes its own way
def test_a_program_that_does_not_end_when_asked_is_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, system: str
) -> None:
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(_exec, "_GRACE", 0.3)
    deaf = "import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"  # the child inherits it
    done = python(deaf + BEAT_APART + "time.sleep(60)", tmp_path, timeout=5)
    assert (done.code, done.timed_out) == (None, True)
    assert not is_beating(tmp_path)


@posix_only
def test_a_program_may_clean_up_at_the_time_limit(tmp_path: Path) -> None:
    code = (
        "import signal, sys, time\n"
        "signal.signal(signal.SIGTERM, lambda *_: sys.exit(print('cleaned up')))\n"
        "time.sleep(60)"
    )
    done = python(code, tmp_path, timeout=3)
    assert (done.stdout.strip(), done.code, done.timed_out) == ("cleaned up", None, True)


@posix_only
def test_what_a_program_leaves_behind_is_stopped(tmp_path: Path) -> None:
    done = python(BEAT, tmp_path)
    assert (done.code, done.timed_out) == (0, False)
    assert not is_beating(tmp_path)


@pytest.mark.parametrize("beat", [BEAT, BEAT_APART])
def test_an_interrupt_stops_the_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, beat: str
) -> None:
    wait = subprocess.Popen.wait
    interrupted: list[subprocess.Popen[bytes]] = []

    def interrupt(process: subprocess.Popen[bytes], timeout: float | None = None) -> int:
        if interrupted:
            return wait(process, timeout)
        while not (tmp_path / "beat").exists():
            time.sleep(0.02)
        interrupted.append(process)
        raise KeyboardInterrupt

    monkeypatch.setattr(subprocess.Popen, "wait", interrupt)
    with pytest.raises(KeyboardInterrupt):
        python(beat + "time.sleep(60)", tmp_path)
    assert interrupted[0].returncode is not None
    assert not is_beating(tmp_path)


def test_an_interrupt_right_after_the_start_stops_the_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, processes: list[Popen]
) -> None:
    def interrupt(_: object) -> None:
        while not (tmp_path / "beat").exists():
            time.sleep(0.02)
        raise KeyboardInterrupt

    monkeypatch.setattr(_exec, "_Drain", interrupt)
    with pytest.raises(KeyboardInterrupt):
        python(BEAT + "time.sleep(60)", tmp_path)
    assert not is_beating(tmp_path)
    processes[0].communicate()  # closes the pipes that nothing read


@posix_only
def test_a_second_interrupt_still_stops_the_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, processes: list[Popen]
) -> None:
    wait = subprocess.Popen.wait

    def interrupt(process: Popen, timeout: float | None = None) -> int:
        if process not in processes:  # the program that lists the processes on macOS
            return wait(process, timeout)
        while not (tmp_path / "beat").exists():
            time.sleep(0.02)
        raise KeyboardInterrupt

    deaf = "import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
    with monkeypatch.context() as patch:
        patch.setattr(subprocess.Popen, "wait", interrupt)  # also while it is asked to end
        with pytest.raises(KeyboardInterrupt):
            python(deaf + BEAT_APART + "time.sleep(60)", tmp_path)
    assert not is_beating(tmp_path)
    processes[0].wait()


@posix_only
def test_a_process_that_left_the_group_cannot_hang_the_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_exec, "_GRACE", 0.3)
    code = (
        "import subprocess, sys; print('mine', flush=True); "
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(8)'], "
        "start_new_session=True)"
    )
    started = time.monotonic()
    done = python(code, tmp_path)
    assert time.monotonic() - started < 6
    assert (done.stdout.strip(), done.code) == ("mine", 0)


def test_a_missing_program_is_named_but_not_its_arguments(tmp_path: Path) -> None:
    with pytest.raises(ProgramError, match="no-such-program") as caught:
        run_program(["no-such-program", SECRET], cwd=tmp_path, env=minimal_environment(), timeout=5)
    assert SECRET not in str(caught.value)


def test_the_program_is_looked_up_on_the_path_it_is_given(tmp_path: Path) -> None:
    name = Path(sys.executable).name
    with pytest.raises(ProgramError):
        run_program([name], cwd=tmp_path, env={"PATH": str(tmp_path)}, timeout=5)
    with pytest.raises(ProgramError):
        run_program([name], cwd=tmp_path, env={}, timeout=5)


def test_a_program_that_cannot_start_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ProgramError, match="cannot be started"):
        python("", tmp_path / "missing")


def test_an_argument_no_program_can_receive_is_not_repeated(tmp_path: Path) -> None:
    with pytest.raises(ProgramError, match="cannot be started") as caught:
        python("", tmp_path, f"{SECRET}\0")
    assert SECRET not in str(caught.value)
    assert caught.value.__cause__ is None


def test_a_program_of_the_current_folder_does_not_stand_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # As Windows does: it looks in the current folder, perhaps the setup under test, first.
    monkeypatch.setattr("shutil.which", lambda name, **_: os.path.join(".", name))  # noqa: PTH118
    with pytest.raises(ProgramError, match="relative"):
        run_program(["git"], cwd=tmp_path, env=minimal_environment(), timeout=5)


@posix_only
def test_a_program_named_by_a_relative_path_is_not_looked_up_in_the_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "copy" / "bin").mkdir(parents=True)
    (tmp_path / "bin").mkdir()
    for folder, word in (("bin", "mine"), ("copy/bin", "planted")):
        script = tmp_path / folder / "tool"
        script.write_text(f"#!/bin/sh\necho {word}\n", encoding="utf-8")
        script.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    done = run_program(["bin/tool"], cwd=tmp_path / "copy", env=minimal_environment(), timeout=60)
    assert done.stdout == "mine\n"


def test_the_environment_holds_what_is_needed_and_what_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("LC_TIME", "XDG_CONFIG_HOME", "TOKEN_ONE", "TOKEN_TWO"):
        monkeypatch.setenv(name, "set")
    monkeypatch.delenv("TOKEN_THREE", raising=False)
    env = minimal_environment(["TOKEN_ONE", "TOKEN_THREE"])
    assert {"PATH", "LC_TIME", "XDG_CONFIG_HOME", "TOKEN_ONE"} <= env.keys()
    assert env.keys().isdisjoint({"TOKEN_TWO", "TOKEN_THREE"})
    code = "import os; print('TOKEN_TWO' in os.environ, os.environ['GIVEN'])"
    assert python(code, tmp_path, GIVEN="yes").stdout.split() == ["False", "yes"]
