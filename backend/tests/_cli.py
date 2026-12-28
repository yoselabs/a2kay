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
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            main(list(argv))
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    return CliRun(out.getvalue(), err.getvalue(), code)
