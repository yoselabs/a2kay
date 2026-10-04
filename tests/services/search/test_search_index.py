"""Embedding + index + hybrid query (loads the bge model once for the module)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.schema import EntityType
from a2kay.services.search import embed
from a2kay.services.search.index import SearchStore
from a2kay.services.search.query import _rrf, search
from tests._helpers import claim_uri, statements_field

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.model


def _schemas() -> dict[str, EntityType]:
    return {"project": EntityType(name="project", file_pattern="Projects/{id}-{slug}/README.md", fields=(statements_field(),))}


def _vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    (v / "Projects" / "7-rate-limiter").mkdir(parents=True)
    (v / "Projects" / "7-rate-limiter" / "README.md").write_text(
        "---\nkind: project\nid: 7\ntitle: Rate Limiter\n---\n# Rate Limiter\n"
        "The token bucket algorithm handles burst traffic by refilling tokens at a fixed rate.\n",
        encoding="utf-8",
    )
    (v / "note.md").write_text("# Misc\nDuckDB ships a VSS extension for HNSW cosine vector search.\n", encoding="utf-8")
    return v


def _chunk(store: SearchStore, chunk_id: int) -> dict[str, Any]:
    """The chunk a `lex`/`vec` hit just named. Asserts rather than indexing `None`.

    `SearchStore.chunk` is Optional because a chunk can be gone; every id here came
    from a query against the same open store one line earlier, so absence is a test
    failure and should read as one rather than as a TypeError.
    """
    row = store.chunk(chunk_id)
    assert row is not None, f"chunk {chunk_id} vanished between the query and the read"
    return row


def _count(store: SearchStore, sql: str) -> int:
    row = store._conn.execute(sql).fetchone()
    assert row is not None
    return int(row[0])


def test_embed_shape_and_query_prefix() -> None:
    docs = embed.embed_documents(["hello world", "another passage"])
    assert len(docs) == 2
    assert all(len(v) == embed.EMBED_DIM for v in docs)
    # query embedding differs from the raw-passage embedding of the same text
    raw = embed.embed_documents(["token bucket"])[0]
    q = embed.embed_query("token bucket")
    assert q != raw


def test_rrf_fuses_and_orders() -> None:
    fused = dict(_rrf([(1, 9.0), (2, 8.0)], [(2, 0.9), (3, 0.8)]))
    # cid 2 appears in both rankings → highest fused score
    assert max(fused, key=fused.get) == 2  # type: ignore[arg-type]


def test_build_then_search_returns_canonical_top_hit(tmp_path: Path) -> None:
    store = SearchStore.open(tmp_path / "search.duckdb")
    assert store.is_built() is False
    stats = store.build(_vault(tmp_path), _schemas())
    assert stats.files == 2
    assert store.is_built() is True
    assert store.embed_pending() == stats.chunks

    hits = search(store, "token bucket burst traffic rate limiting", limit=5).hits
    assert hits, "expected at least one hit"
    top = hits[0]
    assert top.file.endswith("README.md")
    assert top.node_uri == "kay://entity/project/7"
    assert top.type == "project"
    store.close()


def test_lex_leg_finds_exact_term(tmp_path: Path) -> None:
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(_vault(tmp_path), _schemas())
    # 'HNSW' is a rare exact token only in note.md — BM25 leg must surface it.
    lex = store.lex("HNSW", 10)
    files = {_chunk(store, cid)["file"] for cid, _ in lex}
    assert "note.md" in files
    store.close()


def test_index_round_trips_across_reopen(tmp_path: Path) -> None:
    path = tmp_path / "search.duckdb"
    store = SearchStore.open(path)
    store.build(_vault(tmp_path), _schemas())
    store.embed_pending()
    store.close()

    reopened = SearchStore.open(path)
    assert reopened.is_built() is True
    assert reopened.pending(1) == []
    hits = search(reopened, "rate limiter token bucket", limit=3).hits
    assert any(h.file.endswith("README.md") for h in hits)
    reopened.close()


def test_update_file_makes_new_content_searchable_without_touching_others(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    store.embed_pending()
    note_chunks_before = _count(store, "SELECT count(*) FROM search_chunks WHERE file='note.md'")

    # edit the project README with a distinctive new term, then incrementally update
    (v / "Projects" / "7-rate-limiter" / "README.md").write_text(
        "---\nkind: project\nid: 7\ntitle: Rate Limiter\n---\n# Rate Limiter\nNow mentions zorptastic leaky bucket.\n",
        encoding="utf-8",
    )
    store.update_file(v, "Projects/7-rate-limiter/README.md", _schemas())

    hits = search(store, "zorptastic leaky bucket", limit=3).hits
    assert any(h.file.endswith("README.md") for h in hits)
    # unrelated file untouched
    note_chunks_after = _count(store, "SELECT count(*) FROM search_chunks WHERE file='note.md'")
    assert note_chunks_after == note_chunks_before
    store.close()


def test_update_file_keeps_lex_leg_fresh(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    (v / "note.md").write_text("# Misc\nA brand new rare token wibblewob appears here.\n", encoding="utf-8")
    store.update_file(v, "note.md", _schemas())
    lex = store.lex("wibblewob", 10)
    assert {_chunk(store, cid)["file"] for cid, _ in lex} == {"note.md"}
    store.close()


def test_remove_file_drops_only_that_file(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    store.remove_file("note.md")
    assert store.lex("HNSW", 10) == []  # note.md's content is gone
    # the project file still searchable (HNSW still queryable after the delete)
    hits = search(store, "token bucket rate limiter", limit=3).hits
    assert any(h.file.endswith("README.md") for h in hits)
    store.close()


def test_incremental_update_is_noop_before_build(tmp_path: Path) -> None:
    # Before any build: update_file must not create a one-file index (the build reads
    # the file from disk anyway, and a partial index must never look built).
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.update_file(_vault(tmp_path), "note.md", _schemas())
    assert store.is_built() is False
    assert store.pending(10) == []
    store.close()


def test_build_creates_no_hnsw_index(tmp_path: Path) -> None:
    # The vec query ranks by cosine similarity DESC, which DuckDB's HNSW cannot
    # accelerate — so no HNSW index should be built (dead weight + corruption risk).
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(_vault(tmp_path), _schemas())
    names = [r[0] for r in store._conn.execute("SELECT index_name FROM duckdb_indexes() WHERE table_name='search_chunks'").fetchall()]
    assert "hnsw_emb" not in names
    store.close()


def test_vss_extension_not_loaded(tmp_path: Path) -> None:
    # array_cosine_similarity is a core function; with no HNSW index, vss is not needed.
    store = SearchStore.open(tmp_path / "search.duckdb")
    loaded = {r[0] for r in store._conn.execute("SELECT extension_name FROM duckdb_extensions() WHERE loaded").fetchall()}
    assert "vss" not in loaded
    assert "fts" in loaded  # FTS is still required for the BM25 leg
    store.close()


def test_distilled_overlays_not_indexed(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    (v / "me.distilled.md").write_text("# Distilled\nthis overlay must not be searchable zzqq\n", encoding="utf-8")
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    lex = store.lex("zzqq", 10)
    assert lex == []
    store.close()


def test_statement_content_is_searchable_and_joins_to_statement_node(tmp_path: Path) -> None:
    """Round 5: a reified statement's `content` is chunked and carries its own
    `statement_uri`, so a hit graph-joins to the statement node the graph indexer
    independently creates."""
    v = tmp_path / "vault"
    (v / "Projects" / "7-rate-limiter").mkdir(parents=True)
    (v / "Projects" / "7-rate-limiter" / "README.md").write_text(
        '---\nkind: project\nid: 7\ntitle: Rate Limiter\nstatements:\n  - content: "Robin\'s employer is Acme"\n---\n# Rate Limiter\n',
        encoding="utf-8",
    )
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    lex = store.lex("Robin employer Acme", 10)
    node_uris = {_chunk(store, cid)["node_uri"] for cid, _ in lex}
    assert claim_uri("kay://entity/project/7", "Robin's employer is Acme") in node_uris
    store.close()


def test_title_and_aliases_are_searchable(tmp_path: Path) -> None:
    """Round 5: title/aliases are chunked under the entity's own node_uri. Uses a
    body that never mentions the alias, so a hit can only come from the new
    frontmatter chunk (not an accidental body-text match)."""
    v = tmp_path / "vault"
    (v / "Projects" / "7-rate-limiter").mkdir(parents=True)
    (v / "Projects" / "7-rate-limiter" / "README.md").write_text(
        "---\nkind: project\nid: 7\ntitle: Rate Limiter\naliases: ['Zorptastic Governor']\n---\n"
        "# Rate Limiter\nHandles burst traffic via token refill.\n",
        encoding="utf-8",
    )
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    lex = store.lex("Zorptastic Governor", 10)
    node_uris = {_chunk(store, cid)["node_uri"] for cid, _ in lex}
    assert "kay://entity/project/7" in node_uris
    store.close()


def test_body_chunks_are_unaffected_by_frontmatter_chunks(tmp_path: Path) -> None:
    """Frontmatter chunks are additive — the body still chunks and hits as before."""
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    hits = search(store, "token bucket burst traffic rate limiting", limit=5).hits
    assert hits
    assert hits[0].file.endswith("README.md")
    store.close()


def test_update_file_emits_statement_and_title_chunks(tmp_path: Path) -> None:
    """Round 5, incremental path: an a2kay-written entity's statements are
    immediately searchable via `update_file`, not only a full rebuild."""
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    (v / "Projects" / "7-rate-limiter" / "README.md").write_text(
        '---\nkind: project\nid: 7\ntitle: Rate Limiter\nstatements:\n  - content: "Robin\'s employer is Acme"\n---\n# Rate Limiter\n',
        encoding="utf-8",
    )
    store.update_file(v, "Projects/7-rate-limiter/README.md", _schemas())
    lex = store.lex("Robin employer Acme", 10)
    node_uris = {_chunk(store, cid)["node_uri"] for cid, _ in lex}
    assert claim_uri("kay://entity/project/7", "Robin's employer is Acme") in node_uris
    store.close()


def test_top_level_archive_folder_not_indexed(tmp_path: Path) -> None:
    """D7: search shares the graph indexer's walk, so `Archive/` is excluded too."""
    v = _vault(tmp_path)
    (v / "Archive").mkdir()
    (v / "Archive" / "legacy.md").write_text("# Legacy\nthis quokkawomp content must not be searchable\n", encoding="utf-8")
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    lex = store.lex("quokkawomp", 10)
    assert lex == []
    store.close()


# --- deferred FTS rebuild (R186#C5) -----------------------------------------


def test_update_file_defers_the_fts_rebuild(tmp_path: Path) -> None:
    """A write marks BM25 stale instead of rebuilding it.

    The rebuild is O(corpus) — measured at 3.2s over K's ~6k documents — so
    paying it per write made a migration batch quadratic. `lex` pays it once.
    """
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    assert store._fts_is_dirty() is False
    (v / "note.md").write_text("# Misc\nrare token wibblewob.\n", encoding="utf-8")
    store.update_file(v, "note.md", _schemas())
    assert store._fts_is_dirty() is True  # deferred, not rebuilt
    store.lex("wibblewob", 10)
    assert store._fts_is_dirty() is False  # the read paid for it
    store.close()


def test_deferred_rebuild_survives_a_reopen(tmp_path: Path) -> None:
    """The stale marker is a row in the db, not instance state.

    A crash between the write and the next read must not leave a stale BM25
    index looking fresh.
    """
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    (v / "note.md").write_text("# Misc\nrare token wibblewob.\n", encoding="utf-8")
    store.update_file(v, "note.md", _schemas())
    store.close()  # simulate the process dying before any search

    reopened = SearchStore.open(tmp_path / "search.duckdb")
    assert reopened._fts_is_dirty() is True
    lex = reopened.lex("wibblewob", 10)
    assert {_chunk(reopened, cid)["file"] for cid, _ in lex} == {"note.md"}
    reopened.close()


def test_remove_file_keeps_lex_fresh_through_the_deferred_path(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    store.remove_file("note.md")
    assert store._fts_is_dirty() is True
    assert store.lex("HNSW", 10) == []
    assert store._fts_is_dirty() is False
    store.close()


# --- embeddings after the lexical build (search-cold-start) -------------------


def test_embedded_rows_rank_on_the_vector_leg(tmp_path: Path) -> None:
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(_vault(tmp_path), _schemas())
    query = embed.embed_query("algorithm for smoothing bursty request rates")
    assert store.vec(query, 5) == []  # nothing embedded yet
    store.embed_pending()
    top = store.vec(query, 5)[0][0]
    assert _chunk(store, top)["file"].endswith("README.md")
    store.close()


def test_update_file_writes_no_embedding(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.duckdb")
    store.build(v, _schemas())
    store.embed_pending()
    store.update_file(v, "note.md", _schemas())
    assert {cid for cid, _ in store.pending(100)} == {
        int(r[0]) for r in store._conn.execute("SELECT cid FROM search_chunks WHERE file = 'note.md'").fetchall()
    }
    store.close()
