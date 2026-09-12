"""Identity plumbing is path-based: a kernel-only vault (no `profile` kind) still
serves `intro` with a hand-written `Profile/me.md`, and reconcile does not flag it
as an unknown type (design D6)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.app import build_components

if TYPE_CHECKING:
    from pathlib import Path


def _run(coro):
    return asyncio.run(coro)


def _kernel_vault_with_identity(tmp_path: Path):
    c = build_components("kernel-id", vault_root=tmp_path / "v", config_root=tmp_path / "c")
    assert "profile" not in set(c.ontology.names()), "kernel must not register profile"
    me = c.layout.vault_root / "Profile" / "me.md"
    me.parent.mkdir(parents=True, exist_ok=True)
    me.write_text("---\ntype: profile\ntitle: Robin\n---\nStaff engineer.\n", encoding="utf-8")
    return c


def test_intro_works_on_kernel_only_vault_with_handwritten_profile(tmp_path: Path) -> None:
    c = _kernel_vault_with_identity(tmp_path)
    out = _run(c.meta_router.intro())
    # intro assembles from the file by path; a kernel vault (no profile kind) still works.
    assert out is not None
    assert out.ontology is not None  # kernel kinds are advertised


def test_reconcile_does_not_flag_handwritten_profile(tmp_path: Path) -> None:
    c = _kernel_vault_with_identity(tmp_path)
    report = _run(c.admin_router.reconcile())
    assert "Profile/me.md" not in report.orphan, f"me.md flagged as orphan: {report.orphan}"
