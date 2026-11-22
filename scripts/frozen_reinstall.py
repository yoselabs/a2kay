# ruff: noqa: INP001, T201 — a script folder; the report goes to stdout
"""Reinstall the archived build from uv.lock into a DISPOSABLE environment and check it (a2kay-p0h0.100).

The archive gate's frozen reinstall: `git archive` the commit, run this against the unpacked tree (no
`.git` needed), and it builds a throwaway venv holding exactly the versions `uv.lock` pins, installs the
archived project into it, then compares the venv's distributions with the lock through
`a2kay.core.lock_drift.check` (the comparison `a2kay doctor` uses). It never calls `install-owner` and
never touches the owner's uv tool, vault, config or jobs: everything lives under one temp dir.
The desktop extra (macOS-only PyObjC) is left out so the lane runs anywhere.
Usage: python3 scripts/frozen_reinstall.py [--root DIR] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

UI_CHECK = (
    "import sys; from a2kay.transport.ui_static import ui_root; "
    "sys.exit(0 if (ui_root() / 'index.html').is_file() else 'no ui_root index.html')"
)
DEFAULT_ROOT = Path(__file__).resolve().parent.parent


def commands(root: Path, work: Path) -> list[list[str]]:
    """The disposable venv, the lock's pins as requirements, the pinned install, then the project itself."""
    python = (root / ".python-version").read_text(encoding="utf-8").strip()
    venv, pins = work / "venv", work / "pins.txt"
    interpreter = str(venv / "bin" / "python")
    return [
        ["uv", "venv", "--quiet", "--python", python, str(venv)],
        [
            "uv",
            "export",
            "--frozen",
            "--quiet",
            "--no-hashes",
            "--no-dev",
            "--no-emit-project",
            "--output-file",
            str(pins),
        ],
        ["uv", "pip", "install", "--quiet", "--python", interpreter, "--requirement", str(pins)],
        ["uv", "pip", "install", "--quiet", "--python", interpreter, "--no-deps", str(root)],
        # The installed build serves the UI it carries (a2kay-bde0.3): run from outside the tree (-I), so only the wheel counts.
        [interpreter, "-I", "-c", UI_CHECK],
    ]


def installed_in(venv: Path) -> dict[str, str]:
    """The disposable environment's distributions by lock spelling, read from outside it."""
    out = subprocess.run(
        ["uv", "pip", "list", "--python", str(venv / "bin" / "python"), "--format", "json"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return {row["name"].lower().replace("_", "-").replace(".", "-"): row["version"] for row in json.loads(out)}


def verdict(root: Path, installed: Mapping[str, str]) -> tuple[bool, str]:
    """(ok, summary): the installed set against the archived tree's own lock, by core.lock_drift."""
    sys.path.insert(0, str(root / "src"))
    from a2kay.core import lock_drift  # noqa: PLC0415 — the archived tree's own copy, found after the path edit

    result = lock_drift.check(root / "uv.lock", installed=lambda: installed)
    return result.state == "ok", result.summary()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="frozen_reinstall.py", description=__doc__.split("\n\n")[0] if __doc__ else None)
    _ = parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="the archived tree (default: this checkout)")
    _ = parser.add_argument("--dry-run", action="store_true", help="print the commands and run nothing")
    args = parser.parse_args(argv)
    root: Path = args.root.resolve()
    with tempfile.TemporaryDirectory(prefix="a2kay-frozen-") as tmp:
        steps = commands(root, Path(tmp))
        if args.dry_run:
            for step in steps:
                print(shlex.join(step))
            return 0
        for step in steps:
            code = subprocess.run(step, cwd=root, check=False).returncode
            if code != 0:
                return code
        ok, summary = verdict(root, installed_in(Path(tmp) / "venv"))
    print(f"frozen-reinstall: {summary}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
