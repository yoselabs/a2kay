"""A derived store whose indexes drifted is set aside and rebuilt (duckdb/duckdb#26106).

The graph and search sidecars are derived from the vault, so a damaged file is never
repaired: it is moved aside and indexed again. Damage found while serving cannot be
fixed in that process (DuckDB invalidates the database after the fatal), so the store is
marked and the next start rebuilds it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import duckdb
import pytest

from a2kay import app
from a2kay.core.typed_errors import DerivedStoreDamagedError
from a2kay.services import derived_store
from a2kay.services.indexes import GraphIndex
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

DRIFT = "FATAL Error: Invalid Input Error: Failed to delete all rows from index. Only deleted 0 out of 5 rows."
AT = datetime(2026, 10, 2, 12, 0, 0, tzinfo=UTC)


def test_setting_aside_moves_the_file_its_wal_and_the_mark(tmp_path: Path) -> None:
    db = tmp_path / "graph.duckdb"
    for p in (db, tmp_path / "graph.duckdb.wal"):
        p.write_text("x")
    derived_store.mark_for_rebuild(db)

    moved = derived_store.set_aside(db, at=AT)

    assert sorted(p.name for p in moved) == ["graph.duckdb.corrupt-20261002T120000Z", "graph.duckdb.wal.corrupt-20261002T120000Z"]
    assert not db.exists()
    assert not derived_store.needs_rebuild(db)


def _vault(tmp_path: Path) -> tuple[Path, Path]:
    c = init_and_build("d", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    run(c.entity_router.create(type_="note", id_="hello", frontmatter={"title": "Hello"}))
    graph_db = c.layout.graph_db
    c.close()
    return tmp_path / "vault", graph_db


def _rebuilt(tmp_path: Path) -> Any:
    c = app.build_components("d", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    try:
        return run(c.entity_router.read(type_="note", id_="hello")).frontmatter["title"]
    finally:
        c.close()


def test_a_marked_store_is_rebuilt_on_start(tmp_path: Path) -> None:
    _vault_root, graph_db = _vault(tmp_path)
    derived_store.mark_for_rebuild(graph_db)

    assert _rebuilt(tmp_path) == "Hello"
    assert list(graph_db.parent.glob("graph.duckdb.corrupt-*"))
    assert not derived_store.needs_rebuild(graph_db)


def test_drift_found_while_indexing_on_start_rebuilds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _vault_root, graph_db = _vault(tmp_path)
    real = app.index_vault
    calls = {"n": 0}

    def drifting(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            raise duckdb.FatalException(DRIFT)
        return real(*args, **kwargs)

    monkeypatch.setattr(app, "index_vault", drifting)

    assert _rebuilt(tmp_path) == "Hello"
    assert calls["n"] == 2
    assert list(graph_db.parent.glob("graph.duckdb.corrupt-*"))


def test_drift_while_serving_marks_the_store_and_says_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = init_and_build("d", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    try:

        def drifting(*_a: Any, **_k: Any) -> None:
            raise duckdb.FatalException(DRIFT)

        monkeypatch.setattr("a2kay.services.indexes.index_vault", drifting)
        index = GraphIndex(c.layout.vault_root, c.ontology, c.graph)
        with pytest.raises(DerivedStoreDamagedError) as exc:
            index.apply(changed=["Notes/hello.md"])
        assert exc.value.details["reason"] == "index_drift"
        assert derived_store.needs_rebuild(c.layout.graph_db)
    finally:
        c.close()
