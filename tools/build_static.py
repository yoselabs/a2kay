# ruff: noqa: INP001, T201 — a script: it reports on stdout
"""Build the one app's static frontend: ``frontend/`` -> ``frontend/dist/`` -> ``backend/src/a2kay/ui/``.

There is no bundler: the browser loads the UI's files as written. The build copies the files the server serves (the
top-level ``.html``, ``.js``, ``.css`` and ``.svg`` of ``frontend/``, less the stylesheet's source and the test tooling) into
``frontend/dist/``, then ``dist/`` into the backend package, where an installed wheel finds them (hatch ``artifacts``).
``style.css`` is committed (the ``generated-ui-css`` gate step keeps it current), so this needs no node: a host that only
has python can run it. Stdlib only. ``python3 tools/build_static.py``.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DIST = FRONTEND / "dist"
PACKAGED = ROOT / "backend" / "src" / "a2kay" / "ui"
#: Served kinds (``a2kay.transport.ui_static.TYPES``; tests/packaging/test_wheel_ui.py holds the two together).
SERVED = {".html", ".js", ".css", ".svg"}
#: The stylesheet's source and the test tooling: in the folder, not served.
SOURCE_ONLY = {"tailwind.css", "vitest.config.js"}


def served_files(frontend: Path = FRONTEND) -> list[Path]:
    return sorted(f for f in frontend.iterdir() if f.is_file() and f.suffix in SERVED and f.name not in SOURCE_ONLY)


def copy_into(target: Path, files: list[Path]) -> None:
    """Replace ``target`` with exactly ``files`` (a stale file never stays)."""
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    for f in files:
        shutil.copy2(f, target / f.name)


def main() -> int:
    files = served_files()
    if not any(f.name == "index.html" for f in files):
        print(f"build_static: no index.html in {FRONTEND}", file=sys.stderr)
        return 1
    copy_into(DIST, files)
    copy_into(PACKAGED, served_files(DIST))
    print(f"build_static: {len(files)} files -> {DIST.relative_to(ROOT)} -> {PACKAGED.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
