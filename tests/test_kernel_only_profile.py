"""A kernel-only vault serves `intro` from a hand-written `Profile/me.md`, and reconcile
does not flag it: `profile` is a core kind, registered whatever the plugin (ADR 0037)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _kernel_vault_with_identity(tmp_path: Path):
    c = init_and_build("kernel-id", vault_root=tmp_path / "v", config_root=tmp_path / "c")
    assert "profile" in set(c.ontology.names()), "profile is a core kind on every vault"
    me = c.layout.vault_root / "Profile" / "me.md"
    me.parent.mkdir(parents=True, exist_ok=True)
    me.write_text("---\ntype: profile\ntitle: Robin\n---\nStaff engineer.\n", encoding="utf-8")
    return c


def test_intro_works_on_kernel_only_vault_with_handwritten_profile(tmp_path: Path) -> None:
    c = _kernel_vault_with_identity(tmp_path)
    out = run(c.meta_router.intro())
    # intro assembles from the kernel; a kernel-plugin vault still has one.
    assert out is not None
    assert out.catalog is not None and "kernel" in [card.name for card in out.catalog.items]
    assert out.user is None
    user = run(c.meta_router.intro(view="user")).user
    assert user is not None and user.name


def test_reconcile_does_not_flag_handwritten_profile(tmp_path: Path) -> None:
    c = _kernel_vault_with_identity(tmp_path)
    report = run(c.admin_router.reconcile())
    assert "Profile/me.md" not in report.orphan, f"me.md flagged as orphan: {report.orphan}"
