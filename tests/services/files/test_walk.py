"""``indexable_rels`` (``services/files/walk.py``): the order of a whole-vault walk."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.files.walk import indexable_rels

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_a_whole_vault_walk_is_in_path_order_whatever_order_the_filesystem_lists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two same-name entities collide on one uri and the later one in the walk wins, so the order must be the vault's, not the disk's."""
    for rel in ("Orgs/globex/pick.md", "Orgs/acme/pick.md", "a.md"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x", encoding="utf-8")
    real = type(tmp_path).rglob
    monkeypatch.setattr(type(tmp_path), "rglob", lambda self, pattern: iter(sorted(real(self, pattern), reverse=True)))
    assert list(indexable_rels(tmp_path)) == ["Orgs/acme/pick.md", "Orgs/globex/pick.md", "a.md"]
