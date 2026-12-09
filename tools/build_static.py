# ruff: noqa: INP001, T201 — a script: it reports on stdout
"""Copy the committed UI build into the backend package: ``frontend/dist/`` -> ``backend/src/a2kay/ui/``.

The build is committed (ADR 0098): ``just frontend::build`` runs Vite and writes ``frontend/dist/``, and the ``build-check`` gate
step fails when the committed folder is stale. This only copies it, where an installed wheel finds it (hatch ``artifacts``).
No node, no filtering: a host that only has python can run it. Stdlib only. ``python3 tools/build_static.py``.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "frontend" / "dist"
PACKAGED = ROOT / "backend" / "src" / "a2kay" / "ui"


def main() -> int:
    if not (DIST / "index.html").is_file():
        print(f"build_static: no index.html in {DIST}; run `just frontend::build`", file=sys.stderr)
        return 1
    shutil.rmtree(PACKAGED, ignore_errors=True)
    shutil.copytree(DIST, PACKAGED)
    print(f"build_static: {DIST.relative_to(ROOT)} -> {PACKAGED.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
