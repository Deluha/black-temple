"""The program runner: the only code that starts a program.

No shell, an argument list, a time limit, captured and capped output, and an environment that
holds only what the caller passes. What the program started ends with it, as far as the system can
tell.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TYPE_CHECKING

from black_temple._errors import BlackTempleError

if sys.platform == "win32":
    _FLAGS = subprocess.CREATE_NEW_PROCESS_GROUP
else:
    import signal

    _FLAGS = 0

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping, Sequence

_MAX_OUTPUT = 32 * 1024 * 1024  # bytes kept of each stream
_CHUNK = 64 * 1024
_GRACE = 2.0  # seconds for the program to end when asked, and then for its pipes to empty

_PASSED_ON = frozenset(
    {
        *("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "TMPDIR", "TZ"),
        *("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP"),
        *("USERPROFILE", "USERNAME", "HOMEDRIVE", "HOMEPATH"),
        *("APPDATA", "LOCALAPPDATA", "PROGRAMDATA"),
    }
)
_PASSED_ON_PREFIXES = ("LC_", "XDG_", "PROGRAMFILES")


class ProgramError(BlackTempleError):
    """A program cannot be found or started."""


@dataclass(frozen=True)
class Finished:
    """How a program ended and what it printed."""

    code: int | None
    """The exit code, negative for a signal; None where the time limit ended the program."""
    stdout: str
    stderr: str
    timed_out: bool
    truncated: bool
    """Whether it printed more than is kept."""


def minimal_environment(extra: Iterable[str] = ()) -> dict[str, str]:
    """Return the variables every program needs, and those named in ``extra`` that are set."""
    names = {n for n in os.environ if n in _PASSED_ON or n.startswith(_PASSED_ON_PREFIXES)}
    names.update(name for name in extra if name in os.environ)
    return {name: os.environ[name] for name in sorted(names)}


def run_program(
    command: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout: float,
    stdin: str = "",
) -> Finished:
    """Run a program to its end, or stop it after ``timeout`` seconds.

    At the limit, or when this call is interrupted, everything the program started is stopped with
    it; POSIX systems first ask it to end and give it a moment. After a normal end only what is
    still in the program's process group is found and stopped, and on Windows nothing.

    Raises:
        ProgramError: The program cannot be found or started. The message names the program, never
            its arguments, which may hold a secret.
    """
    given = stdin.encode("utf-8", errors="replace")
    threads: list[threading.Thread] = []
    timed_out = False
    process = _start(command, cwd, env)
    try:  # at once, so that an interrupt cannot leave the program running
        output, errors = (_Drain(pipe) for pipe in (process.stdout, process.stderr) if pipe)
        feed = threading.Thread(target=_feed, args=(process.stdin, given), daemon=True)
        for thread in (output, errors, feed):
            thread.start()
            threads.append(thread)
        try:
            process.wait(timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
    finally:
        _stop(process)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(_GRACE)
        # A process that left the group may hold a pipe open for as long as it likes. Its thread is
        # then left behind; what the program itself printed has been read by now.
        deadline = time.monotonic() + _GRACE
        for thread in threads:
            thread.join(max(0.0, deadline - time.monotonic()))
    return Finished(
        code=None if timed_out else process.returncode,
        stdout=output.text(),
        stderr=errors.text(),
        timed_out=timed_out,
        truncated=output.truncated or errors.truncated,
    )


class _Drain(threading.Thread):
    """Reads a pipe to its end, so that the program never waits, but keeps only the first part."""

    def __init__(self, pipe: IO[bytes]) -> None:
        super().__init__(daemon=True)
        self._pipe = pipe
        self._chunks: list[bytes] = []
        self.truncated = False

    def run(self) -> None:
        room = _MAX_OUTPUT
        with self._pipe:
            while chunk := os.read(self._pipe.fileno(), _CHUNK):
                if len(chunk) > room:
                    self.truncated = True
                if room:
                    self._chunks.append(chunk[:room])
                    room -= len(self._chunks[-1])

    def text(self) -> str:
        return b"".join(self._chunks).decode("utf-8", errors="replace")


def _feed(pipe: IO[bytes], given: bytes) -> None:
    with contextlib.suppress(OSError), pipe:  # a program may end without reading its input
        pipe.write(given)


def _start(command: Sequence[str], cwd: Path, env: Mapping[str, str]) -> subprocess.Popen[bytes]:
    name = command[0]
    program = _find(name, env)
    try:
        return subprocess.Popen(  # noqa: S603  # no shell, and the caller names the program
            [program, *command[1:]],
            cwd=cwd,
            env=dict(env),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
            creationflags=_FLAGS,
        )
    except OSError as err:
        message = f"{name} cannot be started: {err.strerror}."
        raise ProgramError(message) from err
    except ValueError:
        message = f"{name} cannot be started: an argument holds a character no program can receive."
        raise ProgramError(message) from None  # the original error may carry the argument


def _find(name: str, env: Mapping[str, str]) -> str:
    """Return the absolute path of a program; a relative one would be looked up in ``cwd``."""
    found = shutil.which(name, path=env.get("PATH", ""))
    if found is None:
        message = f"{name} cannot be found. Install it, or add its folder to PATH, and run again."
        raise ProgramError(message)
    if Path(name).name != name or Path(found).is_absolute():
        return str(Path(found).absolute())
    # Windows looks in the current folder first. That may be the setup under test, whose programs
    # must not stand in for the user's.
    message = f"{name} was found through a relative folder, which is not safe. Run from elsewhere."
    raise ProgramError(message)


if sys.platform == "win32":

    def _stop(process: subprocess.Popen[bytes]) -> None:
        """Stop the program, if it still runs, and what it started."""
        taskkill = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "taskkill.exe")
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(  # noqa: S603  # a program of Windows itself, by its full path
                [str(taskkill), "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                check=False,
                timeout=10,
            )
        process.kill()  # does nothing where the program has ended

else:

    def _stop(process: subprocess.Popen[bytes]) -> None:
        """Stop the program, if it still runs, and what it started."""
        groups = {process.pid}
        try:
            if process.poll() is None:
                # An agent harness gives each command it starts a session, and so a group, of its
                # own. Only while the harness runs does the system tell whose they are.
                groups |= _groups_below(process.pid)
                _signal(groups, signal.SIGTERM)  # a chance to clean up
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(_GRACE)
                groups |= _groups_below(process.pid)
        finally:  # also after a second interrupt
            _signal(groups, signal.SIGKILL)

    def _signal(groups: Iterable[int], number: signal.Signals) -> None:
        for group in groups:
            # Nobody is left, or, on macOS, only a program that ended but is not yet collected.
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(group, number)

    def _groups_below(program: int) -> set[int]:
        """Return the process groups of everything the program started, directly or not."""
        children: dict[int, list[tuple[int, int]]] = {}
        for process, parent, group in _processes():
            children.setdefault(parent, []).append((process, group))
        groups = set()
        pending = [program]
        while pending:
            for process, group in children.pop(pending.pop(), ()):
                pending.append(process)
                groups.add(group)
        return groups

    def _processes() -> Iterator[tuple[int, int, int]]:
        """Yield the number, the parent and the group of every process."""
        if sys.platform == "linux":
            # Not ps: a slim container image has none, or one that knows other options.
            for folder in Path("/proc").glob("[0-9]*"):
                with contextlib.suppress(OSError):  # it has ended since
                    status = (folder / "stat").read_text(encoding="utf-8", errors="replace")
                    # The name before the last bracket may hold spaces and brackets itself.
                    _, parent, group = status.rpartition(")")[2].split()[:3]
                    yield int(folder.name), int(parent), int(group)
        else:
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                listed = subprocess.run(
                    ["/bin/ps", "-A", "-o", "pid=", "-o", "ppid=", "-o", "pgid="],
                    capture_output=True,
                    check=False,
                    timeout=10,
                )
                for line in listed.stdout.splitlines():
                    process, parent, group = map(int, line.split())
                    yield process, parent, group
