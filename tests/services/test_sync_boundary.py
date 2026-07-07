"""a2kay sync-policy boundary: all git goes through the git_porcelain package."""

from __future__ import annotations

import ast
from pathlib import Path

_SYNC = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "services" / "sync.py"


def test_sync_policy_module_makes_no_direct_git_subprocess() -> None:
    tree = ast.parse(_SYNC.read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert "subprocess" not in imported, "sync.py must not import subprocess; all git goes via git_porcelain"
