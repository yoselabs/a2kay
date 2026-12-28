from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from a2kay.transport.ui_static import TYPES

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "frontend" / "dist"


@pytest.mark.slow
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
    unserved = [e.name for e in UI.iterdir() if not e.is_file() or e.suffix not in TYPES]
    assert unserved == []
