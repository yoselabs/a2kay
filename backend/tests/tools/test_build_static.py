"""`tools/build_static.py` copies the committed Vite build into the backend package and does nothing else (ADR 0098): no node,
no filtering, and a stale file in the package never stays."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

TOOL = Path(__file__).resolve().parents[3] / "tools" / "build_static.py"


def _load(root: Path) -> Callable[[], int]:
    """The tool's `main`, pointed at a throwaway repo root."""
    spec = importlib.util.spec_from_file_location("build_static", TOOL)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ns = vars(module)
    ns.update(ROOT=root, DIST=root / "frontend" / "dist", PACKAGED=root / "backend" / "src" / "a2kay" / "ui")
    main: Callable[[], int] = ns["main"]
    return main


def test_the_build_replaces_the_package_copy_with_the_committed_dist(tmp_path: Path) -> None:
    dist = tmp_path / "frontend" / "dist"
    packaged = tmp_path / "backend" / "src" / "a2kay" / "ui"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<title>a2kay</title>")
    (dist / "app.js").write_text("1")
    packaged.mkdir(parents=True)
    (packaged / "stale.js").write_text("old")

    assert _load(tmp_path)() == 0
    assert sorted(p.name for p in packaged.iterdir()) == ["app.js", "index.html"]


def test_a_missing_build_fails_and_names_the_recipe(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _load(tmp_path)() == 1
    assert "just frontend::build" in capsys.readouterr().err
