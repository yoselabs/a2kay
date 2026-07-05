"""Native search index over DuckDB (ADR 0023).

One ``search.duckdb`` file in the derived-data dir, separate from the graph's
single-writer handle. Stores one row per markdown chunk with a local embedding
(`FLOAT[EMBED_DIM]`, HNSW cosine) and the chunk body (FTS/BM25). Each chunk
carries the owning entity's ``node_uri`` (when the file classifies as an entity)
so a hit joins logically to the graph. Build is idempotent: it drops and rebuilds
the table from the shared vault walk.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb

from a2kay.core import frontmatter_io
from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.graph_indexer import _entity_uri, _id_for, _identify_type, iter_indexable
from a2kay.services.search import embed
from a2kay.services.search.chunk import chunk_markdown

if TYPE_CHECKING:
    from a2kay.core.schema import EntityType


@dataclass(frozen=True)
class BuildStats:
    files: int
    chunks: int


def _load_extensions(con: duckdb.DuckDBPyConnection) -> None:
    try:
        con.execute("INSTALL vss; LOAD vss; INSTALL fts; LOAD fts;")
        con.execute("SET hnsw_enable_experimental_persistence=true;")
    except Exception as exc:
        msg = f"DuckDB vss/fts extensions could not be loaded offline (bake them into the image): {exc}"
        raise SearchAssetMissingError(msg) from exc


class SearchStore:
    """Owns the search.duckdb connection (its own file, own single-writer handle)."""

    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self._conn = conn

    @classmethod
    def open(cls, path: Path | str) -> SearchStore:
        target = str(path)
        if target != ":memory:":
            Path(target).parent.mkdir(parents=True, exist_ok=True)
        conn = duckdb.connect(target)
        _load_extensions(conn)
        return cls(conn)

    def close(self) -> None:
        self._conn.close()

    def is_empty(self) -> bool:
        row = self._conn.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = 'search_chunks'").fetchone()
        if not row or row[0] == 0:
            return True
        count_row = self._conn.execute("SELECT count(*) FROM search_chunks").fetchone()
        return count_row is None or count_row[0] == 0

    def build(self, vault: Path, schemas: dict[str, EntityType]) -> BuildStats:
        """Drop and rebuild the chunk index from the shared vault walk (idempotent)."""
        con = self._conn
        con.execute("DROP TABLE IF EXISTS search_chunks")
        con.execute(
            f"CREATE TABLE search_chunks("
            f"cid INTEGER, node_uri VARCHAR, entity_type VARCHAR, file VARCHAR, line INTEGER, "
            f"body VARCHAR, emb FLOAT[{embed.EMBED_DIM}])"
        )

        rows: list[tuple[str | None, str | None, str, int, str]] = []
        file_count = 0
        for path in iter_indexable(vault):
            rel = str(path.relative_to(vault))
            file_rows = self._chunk_rows(vault, rel, schemas)
            if file_rows:
                file_count += 1
                rows.extend(file_rows)

        self._insert_rows(rows, start_cid=0)
        con.execute("CREATE INDEX hnsw_emb ON search_chunks USING HNSW(emb) WITH (metric='cosine')")
        self._refresh_fts()
        return BuildStats(files=file_count, chunks=len(rows))

    # --- incremental updates (reindex-on-write) --------------------------

    def _table_exists(self) -> bool:
        row = self._conn.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = 'search_chunks'").fetchone()
        return bool(row and row[0])

    def _refresh_fts(self) -> None:
        # DuckDB FTS is a static index: re-run after any row change. Tokenize-only
        # (no embedding), so cheap relative to the embed cost.
        self._conn.execute("PRAGMA create_fts_index('search_chunks','cid','body', overwrite=1)")

    def _next_cid(self) -> int:
        row = self._conn.execute("SELECT coalesce(max(cid), -1) FROM search_chunks").fetchone()
        return int(row[0]) + 1 if row else 0

    def _chunk_rows(self, vault: Path, rel: str, schemas: dict[str, EntityType]) -> list[tuple[str | None, str | None, str, int, str]]:
        """(node_uri, entity_type, file, line, text) rows for one file, or [] if unreadable/empty."""
        path = vault / rel
        try:
            doc = frontmatter_io.read(path)
        except (frontmatter_io.FrontmatterError, Exception):
            return []
        node_uri, entity_type = _resolve_node(rel, doc.frontmatter, path, schemas)
        return [(node_uri, entity_type, rel, c.line, c.text) for c in chunk_markdown(doc.body)]

    def _insert_rows(self, rows: list[tuple[str | None, str | None, str, int, str]], start_cid: int) -> None:
        if not rows:
            return
        vectors = embed.embed_documents([r[4] for r in rows])
        self._conn.executemany(
            f"INSERT INTO search_chunks VALUES (?,?,?,?,?,?,?::FLOAT[{embed.EMBED_DIM}])",
            [(start_cid + i, *rows[i], vectors[i]) for i in range(len(rows))],
        )

    def update_file(self, vault: Path, rel: str, schemas: dict[str, EntityType]) -> None:
        """Re-embed just ``rel``'s chunks (delete + insert), refresh FTS.

        No-op when the index has not been built yet: the file is on disk, so the
        lazy/full build will pick it up — incremental update only matters once an
        index exists.
        """
        if not self._table_exists():
            return
        self._conn.execute("DELETE FROM search_chunks WHERE file = ?", [rel])
        self._insert_rows(self._chunk_rows(vault, rel, schemas), start_cid=self._next_cid())
        self._refresh_fts()

    def remove_file(self, rel: str) -> None:
        """Drop ``rel``'s chunks from the index (delete/move-away), refresh FTS."""
        if not self._table_exists():
            return
        self._conn.execute("DELETE FROM search_chunks WHERE file = ?", [rel])
        self._refresh_fts()

    # --- read paths used by query.py -------------------------------------

    def lex(self, query: str, n: int) -> list[tuple[int, float]]:
        rows = self._conn.execute(
            "SELECT cid, score FROM (SELECT cid, fts_main_search_chunks.match_bm25(cid, ?) AS score "
            "FROM search_chunks) WHERE score IS NOT NULL ORDER BY score DESC LIMIT ?",
            [query, n],
        ).fetchall()
        return [(r[0], r[1]) for r in rows]

    def vec(self, qemb: list[float], n: int) -> list[tuple[int, float]]:
        rows = self._conn.execute(
            f"SELECT cid, array_cosine_similarity(emb, ?::FLOAT[{embed.EMBED_DIM}]) AS s FROM search_chunks ORDER BY s DESC LIMIT ?",
            [qemb, n],
        ).fetchall()
        return [(r[0], r[1]) for r in rows]

    def chunk(self, cid: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT node_uri, entity_type, file, line, body FROM search_chunks WHERE cid = ?", [cid]).fetchone()
        if row is None:
            return None
        return {"node_uri": row[0], "entity_type": row[1], "file": row[2], "line": row[3], "body": row[4]}


def _resolve_node(rel: str, fm: dict[str, Any], path: Path, schemas: dict[str, EntityType]) -> tuple[str | None, str | None]:
    """Entity ``node_uri`` + type for a path, or ``(None, None)`` for non-entity content."""
    ident = _identify_type(rel, fm, schemas)
    if ident is None:
        return None, None
    entity_type, captures = ident
    return _entity_uri(entity_type, _id_for(captures, fm, path)), entity_type
