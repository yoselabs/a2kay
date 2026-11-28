"""The built wheel carries the UI at the path the server serves from (a2kay-bde0.3): the UI lives in the top-level `frontend/`
project, `tools/build_static.py` copies the files the server serves into the package and the wheel holds exactly those,
and nothing of the UI's tooling."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from a2kay.transport.ui_static import TYPES

ROOT = Path(__file__).resolve().parents[3]  # the repo: backend/tests/packaging/<this file>
UI = ROOT / "frontend"
#: `tailwind.css` is the stylesheet's source (it compiles into the served `style.css`) and `vitest.config.js` is the UI's test tooling:
#: neither is served.
SOURCE_ONLY = {"tailwind.css", "vitest.config.js"}


@pytest.mark.slow  # a real wheel build through hatchling: ~15 s of disk work no fake can stand in for
def test_the_wheel_holds_exactly_the_ui_files_the_server_serves(tmp_path: Path) -> None:
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_static.py")], check=True, capture_output=True)
    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(ROOT / "backend")], check=True, capture_output=True)
    (wheel,) = tmp_path.glob("*.whl")
    in_wheel = {n.removeprefix("a2kay/ui/") for n in zipfile.ZipFile(wheel).namelist() if n.startswith("a2kay/ui/")}
    served = {f.name for f in UI.iterdir() if f.suffix in TYPES and f.name not in SOURCE_ONLY}
    assert {"index.html", "app.js", "style.css", "d3-force.js"} <= served
    assert in_wheel == served
