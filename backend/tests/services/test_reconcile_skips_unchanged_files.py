"""Boot catch-up parses only the files whose size or modified time moved (unblock-the-loop).

Parsing every file's frontmatter was the whole cost of a start: 82 s on the owner's
7,388-note vault, where reading the size and time of every file takes 0.04 s.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, IdSpec
from a2kay.services import reconciler
from a2kay.services.graph.indexer import index_vault
from a2kay.services.graph.store import GraphStore
from a2kay.services.indexes import IndexSet
from a2kay.services.reconciler import reconcile, scan

if TYPE_CHECKING:
    from pathlib import Path


def _schemas() -> dict[str, EntityType]:
    return {"note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf")}


@dataclass
class _Types:
    schemas: dict[str, EntityType]


def _write(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nid: {path.stem}\ntype: note\n---\n{body}", encoding="utf-8")


def _later(path: Path) -> None:
    """Move the file's modified time forward without changing a byte (a git rewrite)."""
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))


@pytest.fixture
def parses(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every path the scan parses, in order."""
    seen: list[str] = []
    real = reconciler.read_document

    def counting(vault: Path, rel: str) -> object:
        seen.append(rel)
        return real(vault, rel)

    monkeypatch.setattr(reconciler, "read_document", counting)
    return seen


def _vault(root: Path, n: int = 5) -> None:
    for i in range(n):
        _write(root / "Notes" / f"n{i}.md", f"note {i}\n")


def test_an_unchanged_vault_parses_nothing(tmp_path: Path, parses: list[str]) -> None:
    schemas = _schemas()
    _vault(tmp_path)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        report = scan(tmp_path, schemas, store)
    assert report.summary == {"created": 0, "modified": 0, "deleted": 0, "orphan": 0}
    assert parses == []


def test_an_edited_file_is_parsed_and_reported(tmp_path: Path, parses: list[str]) -> None:
    schemas = _schemas()
    _vault(tmp_path)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        _write(tmp_path / "Notes" / "n2.md", "note 2, edited\n")
        _later(tmp_path / "Notes" / "n2.md")
        report = scan(tmp_path, schemas, store)
    assert report.modified == ["Notes/n2.md"]
    assert parses == ["Notes/n2.md"]


def test_a_rewrite_with_the_same_bytes_is_parsed_once(tmp_path: Path, parses: list[str]) -> None:
    """A checkout or stash round trip gives a file a new time and the same content.

    It costs one parse, is not reported as modified, and the next scan skips it: a
    fingerprint left stale would make that file parse on every start forever.
    """
    schemas = _schemas()
    _vault(tmp_path)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        _later(tmp_path / "Notes" / "n1.md")

        report = reconcile(tmp_path, schemas, store, IndexSet.of(tmp_path, _Types(schemas), store, None))
        assert report.modified == []
        assert parses == ["Notes/n1.md"]

        parses.clear()
        scan(tmp_path, schemas, store)
    assert parses == []


def test_an_edit_reconciled_once_is_skipped_after(tmp_path: Path, parses: list[str]) -> None:
    schemas = _schemas()
    _vault(tmp_path)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        _write(tmp_path / "Notes" / "n3.md", "note 3, edited\n")
        _later(tmp_path / "Notes" / "n3.md")
        reconcile(tmp_path, schemas, store, IndexSet.of(tmp_path, _Types(schemas), store, None))

        parses.clear()
        report = scan(tmp_path, schemas, store)
    assert report.modified == []
    assert parses == []


def test_a_scoped_scan_skips_an_unchanged_file_and_reports_an_edit(tmp_path: Path, parses: list[str]) -> None:
    """The watcher's scan over the paths a burst touched uses the same fingerprint."""
    schemas = _schemas()
    _vault(tmp_path)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        _write(tmp_path / "Notes" / "n4.md", "note 4, edited\n")
        _later(tmp_path / "Notes" / "n4.md")
        report = scan(tmp_path, schemas, store, paths=["Notes/n0.md", "Notes/n4.md"])
    assert report.modified == ["Notes/n4.md"]
    assert parses == ["Notes/n4.md"]


def test_a_graph_without_fingerprints_parses_every_file_once(tmp_path: Path, parses: list[str]) -> None:
    """A graph written before fingerprints existed: the first start is as slow as before, the next is fast.

    The table is added beside the others without a schema-version change, so upgrading
    keeps the graph instead of re-deriving every entity.
    """
    schemas = _schemas()
    _vault(tmp_path / "v", n=3)
    vault = tmp_path / "v"
    db = tmp_path / "graph.sqlite"
    with GraphStore.open(db) as store:
        index_vault(vault, schemas, store)
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TABLE file_stamp")

    with GraphStore.open(db) as store:
        reconcile(vault, schemas, store, IndexSet.of(vault, _Types(schemas), store, None))
        assert sorted(parses) == ["Notes/n0.md", "Notes/n1.md", "Notes/n2.md"]
        assert store.get_node("kay://entity/note/n0") is not None  # the graph was kept

        parses.clear()
        scan(vault, schemas, store)
    assert parses == []


def test_a_deleted_file_is_still_reported(tmp_path: Path, parses: list[str]) -> None:
    schemas = _schemas()
    _vault(tmp_path)
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        (tmp_path / "Notes" / "n0.md").unlink()
        report = scan(tmp_path, schemas, store)
    assert report.deleted == ["Notes/n0.md"]
    assert parses == []
