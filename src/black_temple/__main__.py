"""The ``black-temple`` command; ``python -m black_temple`` is the same."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from black_temple._cli import crash_report, parser
from black_temple._console import Console, wants_colour
from black_temple._errors import BlackTempleError
from black_temple._exit_codes import ExitCode
from black_temple._redact import Secrets

if TYPE_CHECKING:
    from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line.

    Args:
        argv: The arguments after the program's name; by default those of the process.

    Returns:
        The exit code of the command that ran, also when it failed or crashed.

    Raises:
        SystemExit: No command ran: ``--help`` or ``--version`` was asked for, or the arguments are
            wrong. ``argparse`` has printed the text and set the exit code.
    """
    argv = sys.argv[1:] if argv is None else argv
    colour = wants_colour(argv)
    arguments = parser(colour=colour).parse_args(argv)
    console = Console(colour=colour and not arguments.quiet)
    try:
        code: ExitCode = arguments.run(arguments, console)
    except BlackTempleError as err:
        secrets = Secrets()  # a name in the message, such as that of a file, may hold one
        # A note names what a failed clean-up has left behind.
        for message in (str(err), *getattr(err, "__notes__", ())):
            console.error(secrets.hide(message))
        return ExitCode.ERROR
    except Exception as err:  # noqa: BLE001  # a traceback would show the message, and so content
        console.error(crash_report(err))
        return ExitCode.ERROR
    return code


if __name__ == "__main__":
    sys.exit(main())
