# ruff: noqa: INP001, T201 — a script folder; the report goes to stdout
"""Install a2kay as the owner's uv tool with exactly the versions uv.lock pins (a2kay-spf5).

`uv tool install` alone resolves afresh and ignores uv.lock: the Mac's server ran onnxruntime
1.31.0 while the gate tested 1.20.1. The lock's pins go in as constraints, so the tool
environment holds the gate-tested set after every `git pull`. Run it from the checkout, again
after each pull (scripts/mac-update.sh does). Usage: python3 scripts/install_owner.py [--dry-run]
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def commands(constraints: Path) -> tuple[list[str], list[str]]:
    """The export of the lock's pins, then the install that takes them as constraints."""
    # --frozen: take uv.lock as it is, never re-lock. The project itself is the editable install below.
    export = ["uv", "export", "--frozen", "--quiet", "--no-hashes", "--no-dev", "--no-emit-project", "--extra", "desktop"]
    # The interpreter the gate tests (.python-version): without it uv picks the newest one installed (3.14 on the Mac).
    python = (ROOT / ".python-version").read_text(encoding="utf-8").strip()
    install = [
        "uv",
        "tool",
        "install",
        "--quiet",
        "--reinstall",
        "--python",
        python,
        "--editable",
        ".[desktop]",
        "--constraints",
        str(constraints),
    ]
    return [*export, "--output-file", str(constraints)], install


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="install_owner.py", description=__doc__.split("\n\n")[0] if __doc__ else None)
    _ = parser.add_argument("--dry-run", action="store_true", help="print the two commands and run nothing")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        export, install = commands(Path(tmp) / "constraints.txt")
        if args.dry_run:
            for command in (export, install):
                print(shlex.join(command))
            return 0
        for command in (export, install):
            code = subprocess.run(command, cwd=ROOT, check=False).returncode
            if code != 0:
                return code
    print("install-owner: the a2kay uv tool holds the versions in uv.lock")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
