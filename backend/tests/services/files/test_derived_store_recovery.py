"""A damaged derived store is set aside and rebuilt (graph-index, sqlite-graph-and-logs D5).

The graph and search sidecars are derived from the vault, so a damaged file is never
repaired: it is moved aside and indexed again. Damage found while serving is not fixed in
that process, so the store is marked and the next start rebuilds it. Damage is SQLite
corruption — never a busy or locked file.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from a2kay import app
from a2kay.core.typed_errors import DerivedStoreDamagedError
from a2kay.services import derived_store
from a2kay.services.indexes import GraphIndex
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

AT = datetime(2026, 10, 2, 12, 0, 0, tzinfo=UTC)


def _corruption(tmp_path: Path) -> sqlite3.DatabaseError:
    """A real SQLite "not a database" error, as a damaged file raises it."""
    bad = tmp_path / "fictional-damage.sqlite"
    bad.write_bytes(b"fictional bytes, not a database" * 200)
    conn = sqlite3.connect(bad)
    try:
        conn.execute("SELECT * FROM sqlite_master").fetchall()
    except sqlite3.DatabaseError as exc:
        return exc
    finally:
        conn.close()
    msg = "expected a corruption error"
    raise AssertionError(msg)


def test_setting_aside_moves_the_file_its_wal_and_the_mark(tmp_path: Path) -> None:
    db = tmp_path / "graph.sqlite"
    for p in (db, tmp_path / "graph.sqlite-wal", tmp_path / "graph.sqlite-shm"):
        p.write_text("x")
    derived_store.mark_for_rebuild(db)

    moved = derived_store.set_aside(db, at=AT)

    assert sorted(p.name for p in moved) == [
        "graph.sqlite-shm.corrupt-20261002T120000Z",
        "graph.sqlite-wal.corrupt-20261002T120000Z",
        "graph.sqlite.corrupt-20261002T120000Z",
    ]
    assert not db.exists()
    assert not derived_store.needs_rebuild(db)


def _vault(tmp_path: Path) -> tuple[Path, Path]:
    c = init_and_build("d", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    run(c.entity_router.create(type_="note", id_="hello", title="Hello"))
    graph_db = c.layout.graph_db
    c.close()
    return tmp_path / "vault", graph_db


def _rebuilt(tmp_path: Path) -> object:
    c = app.build_components("d", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    try:
        return run(c.entity_router.read(ref="note/hello")).title
    finally:
        c.close()


def test_a_marked_store_is_rebuilt_on_start(tmp_path: Path) -> None:
    _vault_root, graph_db = _vault(tmp_path)
    derived_store.mark_for_rebuild(graph_db)

    assert _rebuilt(tmp_path) == "Hello"
    assert list(graph_db.parent.glob("graph.sqlite.corrupt-*"))
    assert not derived_store.needs_rebuild(graph_db)


def test_a_graph_file_that_is_not_a_database_is_set_aside_on_start(tmp_path: Path) -> None:
    """graph-index "A graph file that is not a database is set aside on start"."""
    _vault_root, graph_db = _vault(tmp_path)
    for companion in graph_db.parent.glob("graph.sqlite-*"):
        companion.unlink()
    graph_db.write_bytes(b"fictional bytes, not a database" * 200)

    assert _rebuilt(tmp_path) == "Hello"
    assert list(graph_db.parent.glob("graph.sqlite.corrupt-*"))


def test_corruption_found_while_indexing_on_start_rebuilds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _vault_root, graph_db = _vault(tmp_path)
    damage = _corruption(tmp_path)

    def damaged(*_a: object, **_k: object) -> None:
        raise damage

    monkeypatch.setattr(app, "reconcile", damaged)

    assert _rebuilt(tmp_path) == "Hello"
    assert list(graph_db.parent.glob("graph.sqlite.corrupt-*"))


def test_graph_damage_met_inside_the_boot_refresh_rebuilds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The boot catch-up refreshes through the indexes, which report damage as their typed
    error; the graph is still set aside and indexed again in the same start."""
    vault_root, graph_db = _vault(tmp_path)
    note = vault_root / "Notes" / "hello.md"
    note.write_text(note.read_text(encoding="utf-8") + "\nedited while no server ran\n", encoding="utf-8")
    damage = _corruption(tmp_path)

    def damaged(*_a: object, **_k: object) -> None:
        raise damage

    monkeypatch.setattr("a2kay.services.indexes.index_vault", damaged)

    assert _rebuilt(tmp_path) == "Hello"
    assert list(graph_db.parent.glob("graph.sqlite.corrupt-*"))
    assert not derived_store.needs_rebuild(graph_db)


def test_a_busy_graph_on_start_is_not_damage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _vault(tmp_path)

    def busy(*_a: object, **_k: object) -> None:
        msg = "database is locked"
        raise sqlite3.OperationalError(msg)

    monkeypatch.setattr(app, "reconcile", busy)
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        app.build_components("d", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")


def test_corruption_while_serving_marks_the_store_and_says_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = init_and_build("d", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    damage = _corruption(tmp_path)
    try:

        def damaged(*_a: object, **_k: object) -> None:
            raise damage

        monkeypatch.setattr("a2kay.services.indexes.index_vault", damaged)
        index = GraphIndex(c.layout.vault_root, c.ontology, c.graph)
        with pytest.raises(DerivedStoreDamagedError) as exc:
            index.apply(changed=["Notes/hello.md"])
        assert exc.value.code == "index_drift"
        assert derived_store.needs_rebuild(c.layout.graph_db)
    finally:
        c.close()
