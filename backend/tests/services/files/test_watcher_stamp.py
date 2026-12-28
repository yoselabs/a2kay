from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from git_porcelain.testing import git as _git

from a2kay.core.entity import parse_timestamp
from a2kay.core.files import frontmatter_io
from a2kay.services.history.commits import commit_external_edits
from a2kay.services.history.watcher import stamp_hand_edits
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

AT = datetime(2026, 10, 1, 12, 0, 0, tzinfo=UTC)


def _components(tmp_path: Path) -> Components:
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    c = init_and_build("stamp", vault_root=vault, config_root=tmp_path / "config")
    run(c.entity_router.create(type_="note", id_="orient", title="Orient"))
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "bootstrap")
    return c


def _note(c: Components) -> Path:
    return c.layout.vault_root / "Notes" / "orient.md"


def _edit_by_hand(c: Components, *, drop: str | None = None) -> None:
    doc = frontmatter_io.read(_note(c))
    fm = {k: v for k, v in doc.frontmatter.items() if k != drop}
    frontmatter_io.write(_note(c), doc.with_frontmatter(fm, body=doc.body + "\nEdited by hand.\n"))


def _stamps(c: Components) -> tuple[datetime | None, datetime | None]:
    fm = frontmatter_io.read(_note(c)).frontmatter
    return parse_timestamp(fm.get("created")), parse_timestamp(fm.get("updated"))


async def _batch(c: Components) -> list[str]:
    report = await c.admin_router.reconcile()
    return await stamp_hand_edits(c, [*report.created, *report.modified], at=AT)


def test_a_hand_edit_moves_updated_and_keeps_created(tmp_path: Path) -> None:
    c = _components(tmp_path)
    created, _ = _stamps(c)
    _edit_by_hand(c)

    assert run(_batch(c)) == ["Notes/orient.md"]

    assert _stamps(c) == (created, AT)


def test_a_file_with_no_created_gets_one(tmp_path: Path) -> None:
    c = _components(tmp_path)
    _edit_by_hand(c, drop="created")

    run(_batch(c))

    assert _stamps(c) == (AT, AT)


def test_the_stamp_does_not_stamp_itself(tmp_path: Path) -> None:
    c = _components(tmp_path)
    _edit_by_hand(c)
    run(_batch(c))
    seen: list[object] = []
    c.events.subscribe(seen.append)

    assert run(_batch(c)) == []
    assert seen == []


def test_a_pulled_file_is_not_stamped(tmp_path: Path) -> None:
    c = _components(tmp_path)
    _edit_by_hand(c)
    _git(c.layout.vault_root, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qam", "as if pulled")
    before = _stamps(c)

    assert run(_batch(c)) == []
    assert _stamps(c) == before


def test_the_external_edit_commit_carries_the_stamp(tmp_path: Path) -> None:
    c = _components(tmp_path)
    _edit_by_hand(c)

    run(_batch(c))
    run(commit_external_edits(c.write_scope, c.history))

    assert _git(c.layout.vault_root, "status", "--porcelain") == ""
    assert "updated: '2026-10-01T12:00:00Z'" in _git(c.layout.vault_root, "show", "HEAD:Notes/orient.md")
