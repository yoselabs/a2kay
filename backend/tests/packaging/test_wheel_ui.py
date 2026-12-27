"""The built wheel carries the UI at the path the server serves from (a2kay-bde0.3, ADR 0098): the UI is the top-level `frontend/`
project, its Vite build is committed in `frontend/dist/`, `tools/build_static.py` copies that into the package and the wheel
holds exactly those files, and nothing of the UI's tooling."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from a2kay.transport.ui_static import TYPES

ROOT = Path(__file__).resolve().parents[3]  # the repo: backend/tests/packaging/<this file>
UI = ROOT / "frontend" / "dist"


@pytest.mark.slow  # a real wheel build through hatchling: ~15 s of disk work no fake can stand in for
def test_the_wheel_holds_exactly_the_ui_files_the_server_serves(tmp_path: Path) -> None:
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_static.py")], check=True, capture_output=True)
    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(ROOT / "backend")], check=True, capture_output=True)
    (wheel,) = tmp_path.glob("*.whl")
    names = zipfile.ZipFile(wheel).namelist()
    assert not any(n.startswith(("evals/", "tests/")) for n in names)
    in_wheel = {n.removeprefix("a2kay/ui/") for n in names if n.startswith("a2kay/ui/")}
    served = {f.name for f in UI.iterdir()}
    assert {"index.html", "app.js"} <= served
    assert in_wheel == served


def test_the_committed_build_is_flat_and_every_file_is_a_kind_the_server_serves() -> None:
    """The server refuses a `/` in a name and any suffix outside `TYPES`: a sub-folder or a new asset kind (png, woff2) in the
    build would be a 404 at runtime, so it fails here until `TYPES` learns it."""
    unserved = [e.name for e in UI.iterdir() if not e.is_file() or e.suffix not in TYPES]
    assert unserved == []
