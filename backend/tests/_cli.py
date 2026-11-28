"""The `a2kay` command line, run in this process: what a unit test of a CLI exit code needs.

A child `python -m a2kay` costs a second interpreter and a fresh import of the whole app on
every call (~1.5 s in the container), and a unit test starts no a2kay process (AGENTS.md §2).
`a2kay.__main__.main` takes its argv for exactly this; a process boundary under test belongs
in a use-case scenario (`tests/usecases/`).
"""

from __future__ import annotations

import contextlib
import io
from dataclasses import dataclass

from a2kay.__main__ import main


@dataclass(frozen=True)
class CliRun:
    """What the process would have printed, and its exit code."""

    stdout: str
    stderr: str
    returncode: int


def run_cli(*argv: str) -> CliRun:
    """Run `a2kay <argv>` in-process; a `SystemExit` becomes the exit code, as it would."""
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            main(list(argv))
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    return CliRun(out.getvalue(), err.getvalue(), code)
