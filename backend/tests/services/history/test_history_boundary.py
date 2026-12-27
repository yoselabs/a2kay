"""History's boundary: every git call goes through the git_porcelain package."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[3] / "src" / "a2kay"
# `commits`, `sync` and `sweep` are the history package's git modules (`sync` a package of its own); `vault_clone`
# there runs ssh-keygen, not git.
_GIT_MODULES = {"commits", "sync", "sweep"}
_HISTORY_HOME = ("services", "history")
_HISTORY_MODULES = sorted(
    p
    for p in _SRC.rglob("*.py")
    if "history" in p.stem
    or p.stem == "write_scope"
    or (p.relative_to(_SRC).parts[:2] == _HISTORY_HOME and _GIT_MODULES & {p.stem, p.parent.name})
)


def test_history_modules_exist() -> None:
    assert _HISTORY_MODULES, "no history module found; the boundary test would pass vacuously"


def test_the_history_folder_still_holds_every_git_module() -> None:
    """A stale folder tuple matches nothing and the git modules silently stop being checked."""
    home = _SRC.joinpath(*_HISTORY_HOME)
    missing = {m for m in _GIT_MODULES if not (home / f"{m}.py").is_file() and not (home / m / "__init__.py").is_file()}
    assert not missing, f"no {sorted(missing)} under {home}"
    assert {p.stem if p.parent == home else p.parent.name for p in _HISTORY_MODULES if p.is_relative_to(home)} >= _GIT_MODULES


@pytest.mark.parametrize("module", _HISTORY_MODULES, ids=lambda p: str(p.relative_to(_SRC)))
def test_history_code_makes_no_direct_git_subprocess(module: Path) -> None:
    tree = ast.parse(module.read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert "subprocess" not in imported, f"{module.name} must not import subprocess; all git goes via git_porcelain"
