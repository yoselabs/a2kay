"""Embedding + index + hybrid query, on the suite's fake embedder (`A2KAY_FAKE_MODELS`).

What the real model embeds is the `models` eval (`evals/models/`, `just eval models`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.core.sliced import Breather
from a2kay.services.search import embed
from a2kay.services.search.fuzzy import rrf
from a2kay.services.search.index import SearchStore, integrity_ok
from a2kay.services.search.query import search
from tests._helpers import assessment_uri, statements_field

if TYPE_CHECKING:
    from pathlib import Path


def _schemas() -> dict[str, EntityType]:
    return {
        "project": EntityType(
            id=IdSpec(type="number"),
            name="project",
            file_pattern="Projects/{id}-{slug}/README.md",
            shape="container",
            fields=(statements_field(),),
        )
    }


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


def test_rrf_fuses_and_orders() -> None:
    fused = dict(rrf([([1, 2], 1.0), ([2, 3], 1.0)]))
    # cid 2 appears in both rankings → highest fused score
    assert max(fused, key=fused.get) == 2  # type: ignore[arg-type]


def test_build_then_search_returns_canonical_top_hit(tmp_path: Path) -> None:
    store = SearchStore.open(tmp_path / "search.sqlite")
    assert store.is_built() is False
    stats = store.build(_vault(tmp_path), _schemas())
    assert stats.files == 2
    assert store.is_built() is True
    assert store.embed_pending() == stats.chunks

    hits = search(store, "token bucket burst traffic rate limiting", limit=5, visibility=FULL).hits
    assert hits, "expected at least one hit"
    top = hits[0]
    assert top.file.endswith("README.md")
    assert top.node_uri == "kay://entity/project/7"
    assert top.type == "project"
    store.close()


def test_lex_leg_finds_exact_term(tmp_path: Path) -> None:
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(_vault(tmp_path), _schemas())
    # 'HNSW' is a rare exact token only in note.md — BM25 leg must surface it.
    lex = store.lex("HNSW", 10, visibility=FULL)
    files = {_chunk(store, cid)["file"] for cid, _ in lex}
    assert "note.md" in files
    store.close()


def test_equal_keyword_scores_come_back_in_one_order(tmp_path: Path) -> None:
    """BM25 ties are broken by chunk id, so "the first result" names the same entity every run."""
    v = tmp_path / "vault"
    v.mkdir()
    for name in ("c.md", "a.md", "b.md"):
        (v / name).write_text("# Misc\nThe quokkatie gauge reads high.\n", encoding="utf-8")
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    for hits in (store.lex("quokkatie", 10, visibility=FULL), store.lex_all("quokkatie gauge", 10, visibility=FULL)):
        assert len({score for _, score in hits}) == 1, "precondition: the scores tie"
        assert [cid for cid, _ in hits] == sorted(cid for cid, _ in hits)
    store.close()


def test_index_round_trips_across_reopen(tmp_path: Path) -> None:
    path = tmp_path / "search.sqlite"
    store = SearchStore.open(path)
    store.build(_vault(tmp_path), _schemas())
    store.embed_pending()
    store.close()

    reopened = SearchStore.open(path)
    assert reopened.is_built() is True
    assert reopened.pending(1) == []
    hits = search(reopened, "rate limiter token bucket", limit=3, visibility=FULL).hits
    assert any(h.file.endswith("README.md") for h in hits)
    reopened.close()


def test_update_file_makes_new_content_searchable_without_touching_others(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    store.embed_pending()
    note_chunks_before = _count(store, "SELECT count(*) FROM search_chunks WHERE file='note.md'")

    # edit the project README with a distinctive new term, then incrementally update
    (v / "Projects" / "7-rate-limiter" / "README.md").write_text(
        "---\nkind: project\nid: 7\ntitle: Rate Limiter\n---\n# Rate Limiter\nNow mentions zorptastic leaky bucket.\n",
        encoding="utf-8",
    )
    store.update_file(v, "Projects/7-rate-limiter/README.md", _schemas())

    hits = search(store, "zorptastic leaky bucket", limit=3, visibility=FULL).hits
    assert any(h.file.endswith("README.md") for h in hits)
    # unrelated file untouched
    note_chunks_after = _count(store, "SELECT count(*) FROM search_chunks WHERE file='note.md'")
    assert note_chunks_after == note_chunks_before
    store.close()


def test_update_file_keeps_lex_leg_fresh(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    (v / "note.md").write_text("# Misc\nA brand new rare token wibblewob appears here.\n", encoding="utf-8")
    store.update_file(v, "note.md", _schemas())
    lex = store.lex("wibblewob", 10, visibility=FULL)
    assert {_chunk(store, cid)["file"] for cid, _ in lex} == {"note.md"}
    store.close()


def test_remove_file_drops_only_that_file(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    store.remove_file("note.md")
    assert store.lex("HNSW", 10, visibility=FULL) == []  # note.md's content is gone
    # the project file still searchable (HNSW still queryable after the delete)
    hits = search(store, "token bucket rate limiter", limit=3, visibility=FULL).hits
    assert any(h.file.endswith("README.md") for h in hits)
    store.close()


def test_incremental_update_is_noop_before_build(tmp_path: Path) -> None:
    # Before any build: update_file must not create a one-file index (the build reads
    # the file from disk anyway, and a partial index must never look built).
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.update_file(_vault(tmp_path), "note.md", _schemas())
    assert store.is_built() is False
    assert store.pending(10) == []
    store.close()


def test_the_index_is_sqlite_fts5_with_sqlite_vec_loaded(tmp_path: Path) -> None:
    # BM25 is FTS5; the cosine leg is sqlite-vec's scalar scan, no ANN index to drift.
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(_vault(tmp_path), _schemas())
    sql = {r[0]: r[1] for r in store._conn.execute("SELECT name, sql FROM sqlite_master WHERE name LIKE 'search_%'").fetchall()}
    assert "fts5" in sql["search_fts"]
    assert not any("vec0" in (ddl or "") for ddl in sql.values())
    assert store._conn.execute("SELECT vec_version()").fetchone()
    assert store._conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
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
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    lex = store.lex("Robin employer Acme", 10, visibility=FULL)
    node_uris = {_chunk(store, cid)["node_uri"] for cid, _ in lex}
    assert assessment_uri("kay://entity/project/7", "Robin's employer is Acme") in node_uris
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
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    lex = store.lex("Zorptastic Governor", 10, visibility=FULL)
    node_uris = {_chunk(store, cid)["node_uri"] for cid, _ in lex}
    assert "kay://entity/project/7" in node_uris
    store.close()


def test_body_chunks_are_unaffected_by_frontmatter_chunks(tmp_path: Path) -> None:
    """Frontmatter chunks are additive — the body still chunks and hits as before."""
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    hits = search(store, "token bucket burst traffic rate limiting", limit=5, visibility=FULL).hits
    assert hits
    assert hits[0].file.endswith("README.md")
    store.close()


def test_update_file_emits_statement_and_title_chunks(tmp_path: Path) -> None:
    """Round 5, incremental path: an a2kay-written entity's statements are
    immediately searchable via `update_file`, not only a full rebuild."""
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    (v / "Projects" / "7-rate-limiter" / "README.md").write_text(
        '---\nkind: project\nid: 7\ntitle: Rate Limiter\nstatements:\n  - content: "Robin\'s employer is Acme"\n---\n# Rate Limiter\n',
        encoding="utf-8",
    )
    store.update_file(v, "Projects/7-rate-limiter/README.md", _schemas())
    lex = store.lex("Robin employer Acme", 10, visibility=FULL)
    node_uris = {_chunk(store, cid)["node_uri"] for cid, _ in lex}
    assert assessment_uri("kay://entity/project/7", "Robin's employer is Acme") in node_uris
    store.close()


@pytest.mark.parametrize(
    ("path", "text", "term"),
    [
        pytest.param("me.distilled.md", "# Distilled\nthis overlay must not be searchable zzqq\n", "zzqq", id="distilled-overlay"),
        # D7: search shares the graph indexer's walk, so `Archive/` is excluded too.
        pytest.param(
            "Archive/legacy.md", "# Legacy\nthis quokkawomp content must not be searchable\n", "quokkawomp", id="top-level-archive-folder"
        ),
    ],
)
def test_excluded_files_are_not_indexed(tmp_path: Path, path: str, text: str, term: str) -> None:
    v = _vault(tmp_path)
    (v / path).parent.mkdir(parents=True, exist_ok=True)
    (v / path).write_text(text, encoding="utf-8")
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    lex = store.lex(term, 10, visibility=FULL)
    assert lex == []
    store.close()


# --- per-file FTS (spike/sqlite-search) -------------------------------------


def _fts_ok(store: SearchStore) -> None:
    # On a fresh connection: a long-lived one can report a stale FTS5 structure (D7).
    assert store.path is not None
    assert integrity_ok(store.path)


def test_update_file_reindexes_that_file_in_the_same_transaction(tmp_path: Path) -> None:
    """A write's own rows are searchable at once: no dirty flag, no rebuild on read.

    DuckDB's FTS was a static index rebuilt from the whole corpus (3.2s over ~6k
    documents); FTS5's triggers index exactly the rows a write replaces.
    """
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    other = _count(store, "SELECT count(*) FROM search_chunks WHERE file != 'note.md'")
    (v / "note.md").write_text("# Misc\nrare token wibblewob.\n", encoding="utf-8")
    store.update_file(v, "note.md", _schemas())
    assert not _count(store, "SELECT count(*) FROM search_meta WHERE key LIKE 'fts%'")
    assert {_chunk(store, cid)["file"] for cid, _ in store.lex("wibblewob", 10, visibility=FULL)} == {"note.md"}
    assert store.lex("HNSW", 10, visibility=FULL) == []  # the old text left the index with its rows
    assert _count(store, "SELECT count(*) FROM search_chunks WHERE file != 'note.md'") == other
    _fts_ok(store)
    store.close()


def test_a_reader_on_another_connection_sees_each_committed_write(tmp_path: Path) -> None:
    """A second handle (another process's, in production) reads while this one writes."""
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    other = SearchStore.open(tmp_path / "search.sqlite")
    assert other.lex("HNSW", 10, visibility=FULL)
    (v / "note.md").write_text("# Misc\nrare token wibblewob.\n", encoding="utf-8")
    store.update_file(v, "note.md", _schemas())
    assert other.lex("wibblewob", 10, visibility=FULL)
    assert other.lex("HNSW", 10, visibility=FULL) == []
    other.close()
    store.close()


def test_a_failed_write_leaves_the_index_as_it_was(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    with pytest.raises(RuntimeError), store._write() as con:
        con.execute("DELETE FROM search_chunks WHERE file = 'note.md'")
        raise RuntimeError
    assert store.lex("HNSW", 10, visibility=FULL)
    _fts_ok(store)
    store.close()


def test_remove_file_drops_its_rows_from_the_fts_index(tmp_path: Path) -> None:
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    store.remove_file("note.md")
    assert store.lex("HNSW", 10, visibility=FULL) == []
    _fts_ok(store)
    store.close()


# --- embeddings after the lexical build (search-cold-start) -------------------


def test_embedded_rows_rank_on_the_vector_leg(tmp_path: Path) -> None:
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(_vault(tmp_path), _schemas())
    query = embed.embed_query("algorithm for smoothing bursty request rates")
    assert store.vec(query, 5, visibility=FULL) == []  # nothing embedded yet
    store.embed_pending()
    top = store.vec(query, 5, visibility=FULL)[0][0]
    assert _chunk(store, top)["file"].endswith("README.md")
    store.close()


def test_update_file_embeds_nothing_and_leaves_an_edited_chunk_pending(tmp_path: Path) -> None:
    """The write never embeds; a rewrite with the same text keeps its vectors, an edit leaves that chunk to the pass."""
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    store.embed_pending()
    store.update_file(v, "note.md", _schemas())
    assert store.pending(100) == []
    (v / "note.md").write_text((v / "note.md").read_text() + "\nA new closing line.\n")
    store.update_file(v, "note.md", _schemas())
    assert 0 < len(store.pending(100)) <= len(store._conn.execute("SELECT cid FROM search_chunks WHERE file = 'note.md'").fetchall())
    store.close()


def test_a_second_handle_opens_and_reads_while_a_write_is_in_flight(tmp_path: Path) -> None:
    """A build or update holds the write lock; another handle still opens and reads the last commit."""
    v = _vault(tmp_path)
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v, _schemas())
    with store._write() as con:
        con.execute("DELETE FROM search_chunks")
        other = SearchStore.open(tmp_path / "search.sqlite")
        assert other.lex("HNSW", 10, visibility=FULL)  # the uncommitted delete is invisible
        other.close()
    assert store.lex("HNSW", 10, visibility=FULL) == []
    store.close()


def test_a_build_gives_the_loop_the_gil_between_files_so_healthz_answers_while_it_runs(tmp_path: Path) -> None:
    # A build is pure Python in a worker thread; without rests it held the GIL so that /healthz went
    # unanswered for the whole rebuild of a large vault. Every file is a tick; a zero work time rests on each.
    vault = tmp_path / "vault"
    vault.mkdir()
    for i in range(12):
        (vault / f"note-{i}.md").write_text(f"# Note {i}\nRobin Vale met Acme about the Zephyr plan {i}.\n", encoding="utf-8")
    rests: list[float] = []
    store = SearchStore.open(tmp_path / "search.db")
    store.breather = Breather(work=0.0, rest=0.0, sleep=rests.append)

    _ = store.build(vault, _schemas())

    assert len(rests) == 12
