"""A crash mid-derivation leaves the prior derived state, not half of it.

The indexer re-derives an entity by deleting what it derived last time and
emitting it again — ``delete_edges_from`` then ``_index_edges_for`` in pass 2, and
``delete_derived_from`` then the statement upserts in pass 1. On autocommit the
DELETE lands on its own, so a failure between the two left the entity with ZERO
edges and nothing ever noticed: the next ``changed_only`` run reads an unchanged
content hash and skips the file forever.

``GraphStore.transaction()` already existed; its only caller was a test.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, IdSpec
from a2kay.services import graph_indexer
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore

if TYPE_CHECKING:
    from pathlib import Path


class _CrashError(RuntimeError):
    """The crash — anything that can happen between the delete and the re-emit."""


def _schemas() -> dict[str, EntityType]:
    return {"note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf")}


def _write(vault: Path, slug: str, body: str) -> None:
    path = vault / "Notes" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nid: {slug}\ntype: note\n---\n{body}", encoding="utf-8")


def test_a_crash_between_delete_and_re_emit_keeps_the_prior_edges(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    schemas = _schemas()
    _write(tmp_path, "a", "links to [[note/b]]\n")
    _write(tmp_path, "b", "the target\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        before = store.outgoing("kay://entity/note/a")
        assert before, "precondition: note/a has an edge to index"

        # Touch the file so `changed_only` re-derives it, then fail the re-emit.
        _write(tmp_path, "a", "links to [[note/b]] and says more\n")
        monkeypatch.setattr(graph_indexer, "_index_edges_for", lambda *a, **k: (_ for _ in ()).throw(_CrashError()))
        with pytest.raises(_CrashError):
            index_vault(tmp_path, schemas, store, changed_only=True)

        after = store.outgoing("kay://entity/note/a")
        assert [(e.edge_type, e.target_uri) for e in after] == [(e.edge_type, e.target_uri) for e in before], (
            "the delete committed on its own and the re-emit never ran"
        )
