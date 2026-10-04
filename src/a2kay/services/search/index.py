"""Native search index over DuckDB (ADR 0023).

One ``search.duckdb`` file in the derived-data dir, separate from the graph's
single-writer handle. Stores one row per markdown chunk with a local embedding
(`FLOAT[EMBED_DIM]`, ranked by a core `array_cosine_similarity` scan — no HNSW
index) and the chunk body (FTS/BM25). Each chunk
carries the owning entity's ``node_uri`` (when the file classifies as an entity)
so a hit joins logically to the graph. Build is idempotent: it drops and rebuilds
the table from the shared vault walk.

Lexical first (search-cold-start). ``build`` and ``update_file`` write chunks with
``emb = NULL`` and never import the embedding stack; ``embed_pending`` fills the
vectors afterwards. Loading that stack is 12-40 s in a fresh process, so a cold
keyword search or a write must not pay for it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from duckdb_sidecar import connect

from a2kay.core.coerce import opt_str, str_seq
from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.asks import ASK_KIND
from a2kay.services.files.walk import entity_of, iter_indexable, read_document
from a2kay.services.graph_inline_index import inline_items
from a2kay.services.search import embed
from a2kay.services.search.chunk import chunk_markdown

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    import duckdb

    from a2kay.core.schema import EntityType


#: Bump when the chunk table's shape or what goes into a chunk changes: the next open
#: then sees a stale marker and rebuilds.
SCHEMA_VERSION = 1

#: What a built index was built with. The `(MODEL_NAME, EMBED_DIM)` pair is the
#: boundary `embed.py` names; an index built under another one is cold.
BUILT_MARKER = f"{embed.MODEL_NAME}:{embed.EMBED_DIM}:{SCHEMA_VERSION}"

#: Rows embedded per batch. Small, so a writer waiting behind one waits briefly.
EMBED_BATCH = 64

_Row = tuple[str | None, str | None, str, int, str]


@dataclass(frozen=True)
class BuildStats:
    files: int
    chunks: int


def _load_extensions(con: duckdb.DuckDBPyConnection) -> None:
    # Only FTS (BM25) is an extension. Vector similarity uses the core
    # `array_cosine_similarity` scan — no `vss`/HNSW, so nothing else to load.
    try:
        con.execute("INSTALL fts; LOAD fts;")
    except Exception as exc:
        msg = f"DuckDB fts extension could not be loaded offline (bake it into the image): {exc}"
        raise SearchAssetMissingError(msg) from exc


class SearchStore:
    """Owns the search.duckdb connection (its own file, own single-writer handle)."""

    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self._conn = conn
        #: The file this store lives in; ``None`` in memory (``derived_store``).
        self.path: Path | None = None

    @classmethod
    def open(cls, path: Path | str) -> SearchStore:
        conn = connect(path)
        _load_extensions(conn)
        store = cls(conn)
        store.path = None if str(path) == ":memory:" else Path(path)
        return store

    def close(self) -> None:
        self._conn.close()

    def is_built(self) -> bool:
        """Whether a build under the current model, dimension and schema finished.

        A marker, not a row count: an empty vault builds to zero rows and is still
        built, and an index built under another model is not.
        """
        # Asked from the loop and from a build's worker thread alike, so it reads on a
        # cursor of its own: a result pending on the shared connection would be read by
        # whichever thread fetched next. Read-only, too — a build may hold a transaction.
        con = self._conn.cursor()
        try:
            if con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = 'search_meta'").fetchone() == (0,):
                return False
            row = con.execute("SELECT value FROM search_meta WHERE key = 'built'").fetchone()
            return row is not None and row[0] == BUILT_MARKER
        finally:
            con.close()

    def has_embeddings(self) -> bool:
        """Whether any chunk is embedded yet — if none is, a dense leg has nothing to rank."""
        if not self._table_exists():
            return False
        return self._conn.execute("SELECT EXISTS (SELECT 1 FROM search_chunks WHERE emb IS NOT NULL)").fetchone() == (True,)

    def build(self, vault: Path, schemas: dict[str, EntityType]) -> BuildStats:
        """Drop and rebuild the chunk index from the shared vault walk (idempotent).

        Lexical only: every row is written with ``emb = NULL`` and nothing loads the
        embedding model; :meth:`embed_pending` fills the vectors.

        Runs on its own cursor in one transaction, so it may run in a worker thread
        while the event loop keeps reading through the main connection: a reader sees
        the previous index or the finished one, never a dropped table.
        """
        rows: list[_Row] = []
        file_count = 0
        for path in iter_indexable(vault):
            rel = str(path.relative_to(vault))
            file_rows = self._chunk_rows(vault, rel, schemas)
            if file_rows:
                file_count += 1
                rows.extend(file_rows)

        con = self._conn.cursor()
        try:
            con.execute("BEGIN")
            con.execute("CREATE TABLE IF NOT EXISTS search_meta(key VARCHAR PRIMARY KEY, value VARCHAR)")
            con.execute("DROP TABLE IF EXISTS search_chunks")
            con.execute(
                f"CREATE TABLE search_chunks("
                f"cid INTEGER, node_uri VARCHAR, type VARCHAR, file VARCHAR, line INTEGER, "
                f"body VARCHAR, emb FLOAT[{embed.EMBED_DIM}])"
            )
            _insert_rows(con, rows, start_cid=0)
            con.execute(_CREATE_FTS)
            con.execute("INSERT OR REPLACE INTO search_meta VALUES ('fts_dirty', '0'), ('built', ?)", [BUILT_MARKER])
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()
        return BuildStats(files=file_count, chunks=len(rows))

    # --- embeddings, filled after the lexical build ------------------------

    def pending(self, limit: int) -> list[tuple[int, str]]:
        """Up to ``limit`` ``(cid, body)`` rows that have no embedding yet."""
        if not self._table_exists():
            return []
        rows = self._conn.execute("SELECT cid, body FROM search_chunks WHERE emb IS NULL ORDER BY cid LIMIT ?", [limit]).fetchall()
        return [(int(r[0]), str(r[1])) for r in rows]

    def fill(self, rows: Sequence[tuple[int, str, list[float]]]) -> None:
        """Store ``(cid, body, vector)`` embeddings computed from :meth:`pending` rows.

        Matches the body as well as the cid. ``cid`` is ``max + 1``, so a delete and an
        insert between reading a row and filling it can hand its cid to another chunk;
        a vector lands only on a row holding the text it was computed from.
        """
        if not rows:
            return
        self._conn.executemany(
            f"UPDATE search_chunks SET emb = ?::FLOAT[{embed.EMBED_DIM}] WHERE cid = ? AND body = ? AND emb IS NULL",  # noqa: S608 — EMBED_DIM is an int constant; the row values are `?` binds
            [(vector, cid, body) for cid, body, vector in rows],
        )

    def embed_pending(self, batch: int = EMBED_BATCH) -> int:
        """Embed every row that has none, ``batch`` at a time; returns how many.

        The synchronous path, for a caller with no event loop to keep free
        (``admin.reindex``). Under ``serve`` the warm service runs the same three
        steps with the embedding off the loop.
        """
        done = 0
        while todo := self.pending(batch):
            vectors = embed.embed_documents([body for _, body in todo])
            self.fill([(cid, body, vectors[i]) for i, (cid, body) in enumerate(todo)])
            done += len(todo)
        return done

    # --- incremental updates (reindex-on-write) --------------------------

    def _table_exists(self, name: str = "search_chunks") -> bool:
        row = self._conn.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [name]).fetchone()
        return bool(row and row[0])

    def _refresh_fts(self) -> None:
        # DuckDB FTS is a static index: the only way to reflect a row change is to
        # rebuild the whole thing. That is O(corpus), not O(change) — measured at
        # 3.2s over K's ~6k documents and rising linearly — so it must NOT run per
        # write. Callers mark the index dirty instead; `lex` rebuilds on demand.
        self._conn.execute(_CREATE_FTS)

    # --- deferred FTS rebuild --------------------------------------------
    #
    # A write marks the BM25 index stale; the next lexical read rebuilds it once.
    # The flag is a row in the same DuckDB file rather than instance state, so a
    # crash or restart between the write and the read cannot leave a stale index
    # looking fresh. Vector search is unaffected: it reads `emb`, which `embed_pending` fills.

    def _ensure_meta(self) -> None:
        self._conn.execute("CREATE TABLE IF NOT EXISTS search_meta(key VARCHAR PRIMARY KEY, value VARCHAR)")

    def _set_fts_dirty(self, *, dirty: bool) -> None:
        self._ensure_meta()
        self._conn.execute("DELETE FROM search_meta WHERE key = 'fts_dirty'")
        self._conn.execute("INSERT INTO search_meta VALUES ('fts_dirty', ?)", ["1" if dirty else "0"])

    def _fts_is_dirty(self) -> bool:
        self._ensure_meta()
        row = self._conn.execute("SELECT value FROM search_meta WHERE key = 'fts_dirty'").fetchone()
        return bool(row) and row[0] == "1"

    def _ensure_fts(self) -> None:
        """Rebuild the BM25 index if a write marked it stale. Called by `lex` only."""
        if self._fts_is_dirty():
            self._refresh_fts()
            self._set_fts_dirty(dirty=False)

    def _next_cid(self) -> int:
        row = self._conn.execute("SELECT coalesce(max(cid), -1) FROM search_chunks").fetchone()
        return int(row[0]) + 1 if row else 0

    def _chunk_rows(self, vault: Path, rel: str, schemas: dict[str, EntityType]) -> list[_Row]:
        """(node_uri, type_, file, line, text) rows for one file, or [] if unreadable/empty.

        Body chunks first, then — for a file that resolves as an entity (Round 5) —
        frontmatter chunks: one per inline item (carrying the item's own `node_uri`)
        and a title/aliases identity chunk (the entity's own `node_uri`). Shared by
        both the full build and the incremental `update_file` path (both route
        through here), so an a2kay-written entity's items are immediately searchable
        either way.
        """
        doc = read_document(vault, rel)
        if doc is None:
            return []
        # Non-entity markdown is still searchable — its chunks carry no `node_uri`.
        entity = entity_of(vault, rel, doc, schemas)
        if entity is None:
            return [(None, None, rel, c.line, c.text) for c in chunk_markdown(doc.body)]
        if entity.type in _UNSEARCHED_KINDS:
            return []
        node_uri = str(entity.ref)
        rows: list[_Row] = [(node_uri, entity.type, rel, c.line, c.text) for c in chunk_markdown(entity.body)]
        rows.extend(_frontmatter_chunk_rows(node_uri, entity.type, entity.fields, schemas.get(entity.type), rel))
        return rows

    def update_file(self, vault: Path, rel: str, schemas: dict[str, EntityType]) -> None:
        """Replace just ``rel``'s chunks (delete + insert, ``emb = NULL``), mark FTS stale.

        Never embeds: a write must not load the model, and in a fresh process the first
        one would import it while holding the write guard. ``embed_pending`` fills them.

        No-op while the index is not built: the file is on disk, so the build reads it.
        """
        if not self.is_built():
            return
        self._conn.execute("DELETE FROM search_chunks WHERE file = ?", [rel])
        _insert_rows(self._conn, self._chunk_rows(vault, rel, schemas), start_cid=self._next_cid())
        self._set_fts_dirty(dirty=True)

    def remove_file(self, rel: str) -> None:
        """Drop ``rel``'s chunks from the index (delete/move-away), mark FTS stale."""
        if not self.is_built():
            return
        self._conn.execute("DELETE FROM search_chunks WHERE file = ?", [rel])
        self._set_fts_dirty(dirty=True)

    # --- read paths used by query.py -------------------------------------

    def lex(self, query: str, n: int, *, kinds: Collection[str] | None = None) -> list[tuple[int, float]]:
        """Top-``n`` BM25 hits, optionally restricted to chunks of the named entity kinds.

        ``kinds`` exists for a caller that is looking for one kind of row and would
        otherwise have its hits crowded out of the top ``n`` by everything else —
        the evidence matcher wants claim chunks only, and a document-text query
        returns mostly body chunks.
        """
        self._ensure_fts()
        where, kind_params = _kind_filter(kinds)
        rows = self._conn.execute(
            f"SELECT cid, score FROM (SELECT cid, type, fts_main_search_chunks.match_bm25(cid, ?) AS score "  # noqa: S608 — `where` is built from `?` placeholders only; values bind
            f"FROM search_chunks) WHERE score IS NOT NULL{where} ORDER BY score DESC LIMIT ?",
            [query, *kind_params, n],
        ).fetchall()
        return [(r[0], r[1]) for r in rows]

    def text_for(self, node_uri: str) -> str:
        """The indexed text of one entity's own chunks, joined (inline-item rows excluded).

        The evidence matcher queries WITH a document's text instead of once per open
        statement, so it needs that text back out of the index rather than re-reading
        and re-chunking the file.
        """
        rows = self._conn.execute(
            "SELECT body FROM search_chunks WHERE node_uri = ? ORDER BY cid",
            [node_uri],
        ).fetchall()
        return "\n".join(str(r[0]) for r in rows if r[0])

    def vec(self, qemb: list[float], n: int, *, kinds: Collection[str] | None = None) -> list[tuple[int, float]]:
        """Top-``n`` chunks by cosine similarity. A chunk not embedded yet is not ranked
        here; the lexical leg still reaches it."""
        where, kind_params = _kind_filter(kinds)
        rows = self._conn.execute(
            f"SELECT cid, array_cosine_similarity(emb, ?::FLOAT[{embed.EMBED_DIM}]) AS s FROM search_chunks "  # noqa: S608 — EMBED_DIM is an int constant; `where` is `?` placeholders; values bind
            f"WHERE emb IS NOT NULL{where} ORDER BY s DESC LIMIT ?",
            [qemb, *kind_params, n],
        ).fetchall()
        return [(r[0], r[1]) for r in rows]

    def chunk(self, cid: int) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT node_uri, type, file, line, body FROM search_chunks WHERE cid = ?", [cid]).fetchone()
        if row is None:
            return None
        return {"node_uri": row[0], "type_": row[1], "file": row[2], "line": row[3], "body": row[4]}


_CREATE_FTS = "PRAGMA create_fts_index('search_chunks','cid','body', overwrite=1)"


def _insert_rows(con: duckdb.DuckDBPyConnection, rows: list[_Row], start_cid: int) -> None:
    """Insert chunk rows with no embedding."""
    if not rows:
        return
    con.executemany(
        "INSERT INTO search_chunks VALUES (?,?,?,?,?,?,NULL)",
        [(start_cid + i, *row) for i, row in enumerate(rows)],
    )


#: Kinds that are not knowledge: an ask is a question waiting for the owner (asks).
_UNSEARCHED_KINDS = frozenset({ASK_KIND})


def _kind_filter(kinds: Collection[str] | None) -> tuple[str, list[str]]:
    """An ``AND type IN (...)`` clause and its binds; empty when every kind is wanted."""
    if not kinds:
        return "", []
    return f" AND type IN ({', '.join('?' * len(kinds))})", list(kinds)


def _frontmatter_chunk_rows(
    node_uri: str,
    type_: str | None,
    fm: dict[str, Any],
    schema: EntityType | None,
    rel: str,
) -> list[_Row]:
    """Round 5 frontmatter chunks for one already-resolved entity.

    Inline-item chunks reuse the graph indexer's own parser (``inline_items`` from
    ``graph_inline_index`` — the single parse rule, not duplicated here), so a
    search hit never joins to an item node the graph indexer itself would not make.
    Each chunk is the item's key value, typed with its inline kind. The identity
    chunk (title + aliases) is written for every resolved entity.
    ``line`` is the frontmatter line (1): these rows join by ``node_uri``, not line.
    """
    rows: list[_Row] = []
    rows.extend((item.uri, item.kind, rel, 1, item.title) for item in inline_items(node_uri, schema, fm))
    title = opt_str(fm.get("title"))
    aliases = str_seq(fm.get("aliases"))
    identity_text = "\n".join([title, *aliases] if title is not None else aliases)
    if identity_text.strip():
        rows.append((node_uri, type_, rel, 1, identity_text))
    return rows
