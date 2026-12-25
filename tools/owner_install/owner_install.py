# ruff: noqa: INP001, T201 — a tool folder; the report goes to stdout
"""The owner's a2kay install: a2kay as a uv tool with exactly the versions uv.lock pins (a2kay-spf5).

    python3 tools/owner_install/owner_install.py install [--dry-run]

`uv tool install` alone resolves afresh and ignores uv.lock (the Mac's server ran onnxruntime 1.31.0 while the gate tested
1.20.1), so the lock's pins go in as constraints. Run it from the checkout; `a2kay owner-update` does after each pull.
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

ROOT = Path(__file__).resolve().parents[2]
#: The Python project (pyproject.toml, uv.lock, .python-version, src/) inside the checkout.
BACKEND = "backend"


def export_pins(output: Path, *extra: str) -> list[str]:
    """The export of uv.lock's pins (--frozen: the lock as it is, never re-locked; no hashes, no dev group, no project itself)."""
    return [
        "uv",
        "export",
        "--project",
        BACKEND,
        "--frozen",
        "--quiet",
        "--no-hashes",
        "--no-dev",
        "--no-emit-project",
        *extra,
        "--output-file",
        str(output),
    ]


def python_pin(root: Path) -> str:
    """The interpreter the gate tests (.python-version): without it uv picks the newest one installed (3.14 on the Mac)."""
    return (root / BACKEND / ".python-version").read_text(encoding="utf-8").strip()


def install_commands(constraints: Path) -> tuple[list[str], list[str]]:
    """The export of the lock's pins, then the uv tool install that takes them as constraints."""
    install = [
        "uv",
        "tool",
        "install",
        "--quiet",
        "--reinstall",
        "--python",
        python_pin(ROOT),
        "--editable",
        f"./{BACKEND}[desktop]",
        "--constraints",
        str(constraints),
    ]
    return export_pins(constraints, "--extra", "desktop"), install


def _run_all(commands: Sequence[Sequence[str]], cwd: Path) -> int:
    for command in commands:
        code = subprocess.run(command, cwd=cwd, check=False).returncode
        if code != 0:
            return code
    return 0


def install(args: argparse.Namespace) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        commands = install_commands(Path(tmp) / "constraints.txt")
        if args.dry_run:
            for command in commands:
                print(shlex.join(command))
            return 0
        code = _run_all(commands, ROOT)
    if code == 0:
        print("install-owner: the a2kay uv tool holds the versions in uv.lock")
    return code


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="owner_install.py", description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("install", help="the owner's uv tool at the versions uv.lock pins")
    _ = one.add_argument("--dry-run", action="store_true", help="print the two commands and run nothing")
    one.set_defaults(run=install)
    args = parser.parse_args(argv)
    return int(args.run(args))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
