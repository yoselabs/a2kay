# ruff: noqa: INP001, T201 — a script folder; the report goes to stdout
"""Install a2kay as the owner's uv tool with exactly the versions uv.lock pins (a2kay-spf5).

`uv tool install` alone resolves afresh and ignores uv.lock: the Mac's server ran onnxruntime
1.31.0 while the gate tested 1.20.1. The lock's pins go in as constraints, so the tool
environment holds the gate-tested set after every `git pull`. Run it from the checkout, again
after each pull (scripts/mac-update.sh does). Usage: python3 scripts/install_owner.py [extra uv args]
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(extra: list[str]) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        constraints = Path(tmp) / "constraints.txt"
        # --frozen: take uv.lock as it is, never re-lock. The project itself is the editable install below.
        export = ["uv", "export", "--frozen", "--quiet", "--no-hashes", "--no-dev", "--no-emit-project", "--extra", "desktop"]
        code = subprocess.run([*export, "--output-file", str(constraints)], cwd=ROOT, check=False).returncode
        if code != 0:
            return code
        install = ["uv", "tool", "install", "--quiet", "--reinstall", "--editable", ".[desktop]", "--constraints", str(constraints)]
        code = subprocess.run([*install, *extra], cwd=ROOT, check=False).returncode
    if code == 0:
        print("install-owner: the a2kay uv tool holds the versions in uv.lock")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
