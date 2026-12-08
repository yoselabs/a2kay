"""Native search index over SQLite (ADR 0023, sqlite-search).

One ``search.sqlite`` file in the derived-data dir, in WAL mode. Stores one row per
markdown chunk with the chunk body, an FTS5 index over it (BM25), and a local
embedding (a float32 blob, ranked by sqlite-vec's ``vec_distance_cosine`` scan — no
ANN index). Each chunk carries the owning entity's ``node_uri`` (when the file
classifies as an entity) so a hit joins logically to the graph.

The FTS5 table is an external-content index over ``search_fts_src`` — a view of
``search_chunks`` whose body is folded (`ёлка` read as `елка`, ``match.fold_sql``) —
kept current by an insert and a delete trigger that fold the same way. A write
therefore re-indexes exactly the rows it replaces, inside its own transaction: there
is no dirty flag and no whole-index rebuild on the next read.

Two connections: a writer (the build, per-file updates, embeddings — serialized by the
caller's write guard and a lock here) and a reader for everything else. Under WAL a
reader sees the last committed state and never waits for the writer, so a build in a
worker thread or another process's reader never sees half an index.

Lexical first (search-cold-start). ``build`` and ``update_file`` write chunks with
``emb = NULL`` and never import the embedding stack; ``embed_pending`` fills the
vectors afterwards — entities first, then conversations, then docs, then markdown no kind
places (:data:`EMBED_ORDER`), newest first within each (``recency``), so the fuzzy tier serves the entities early
and the notes most likely asked about next. A kind the owner lists in ``skip_kinds`` is never embedded.

Vectors also go to an embedding cache (``embed-cache.sqlite``, beside this file and never
rebuilt with it), keyed by the model and the exact text embedded: a rebuild after damage
or a schema change reads them back instead of re-embedding the vault. After the first
full pass over a build, the cache drops what that pass did not use.

The parts are the submodules: ``conn`` (the connections), ``reads`` (every read path), ``vectors`` (the embeddings) and
``chunk_rows`` (the rows a vault file makes); :class:`SearchStore` is what writes the table, over all of them.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import sqlite_sidecar
from anyembed import EmbeddingCache

from a2kay.services.files.walk import VaultReader, iter_indexable
from a2kay.services.search import embed
from a2kay.services.search.index.chunk_rows import INSERT as _INSERT
from a2kay.services.search.index.chunk_rows import Row as _Row
from a2kay.services.search.index.chunk_rows import rows_of_file
from a2kay.services.search.index.conn import as_blob, as_int, as_str, as_text, connect
from a2kay.services.search.index.reads import LEX_TERMS as LEX_TERMS
from a2kay.services.search.index.reads import GroupMatch as GroupMatch
from a2kay.services.search.index.vectors import (
    _WITH_PARENT,
    EMBED_CACHE_FILE,
    EMBED_ORDER,
    EMBED_RECENCY,
    SearchEmbeddings,
    embed_text,
    header,
)
from a2kay.services.search.index.vectors import (
    Coverage as Coverage,
)
from a2kay.services.search.match import FTS_CONFIG, FTS_TOKENIZE, fold_sql

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Mapping, Sequence

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI

#: Bump when the chunk table's shape or what goes into a chunk changes: the next open
#: then sees a stale marker and rebuilds.
# 7: a chunk inside a line too long for one read part names its own characters; 8: attachment text (ADR 0054);
# 9: recency (embed order, ADR 0073)
SCHEMA_VERSION = 9

#: What a built index was built with. The `(MODEL_NAME, EMBED_DIM)` pair is the
#: boundary `embed.py` names, and the tokenizer decides what a keyword matches; an index
#: built under another one is cold, and the cold path rebuilds it (sqlite-search D4).
BUILT_MARKER = f"{embed.MODEL_NAME}:{embed.EMBED_DIM}:{SCHEMA_VERSION}:{FTS_CONFIG}"

_SCHEMA = (
    # `emb` sits before `body`: a scan that reads only the vector (or asks whether it is
    # NULL) stops at the record header instead of walking a long body's overflow pages.
    (
        "CREATE TABLE search_chunks(cid INTEGER PRIMARY KEY, node_uri TEXT, type TEXT, file TEXT NOT NULL, "
        "line INTEGER NOT NULL, emb BLOB, body TEXT NOT NULL, title TEXT, parent TEXT, heading TEXT, section TEXT, "
        # The owning entity's effective sensitivity rank: every read filters on it in SQL,
        # before ranking (entity-sensitivity D4, D7).
        "sens INTEGER NOT NULL DEFAULT 0, attachment TEXT, recency REAL NOT NULL DEFAULT 0)"
    ),
    "CREATE INDEX search_chunks_file ON search_chunks(file)",
    "CREATE INDEX search_chunks_key ON search_chunks(coalesce(node_uri, file))",
    "CREATE INDEX search_chunks_node ON search_chunks(node_uri)",
    f"CREATE INDEX search_chunks_pending ON search_chunks({EMBED_ORDER}, {EMBED_RECENCY}, cid) WHERE emb IS NULL",
    "CREATE INDEX search_chunks_embedded ON search_chunks(cid) WHERE emb IS NOT NULL",
    # What the keyword index reads: the body folded before the tokenizer sees it. A view,
    # so `rebuild` and `integrity-check` read the same folded text the triggers write; a
    # further indexed column (a stemmed copy, say) is one more column here and in the FTS.
    f"CREATE VIEW search_fts_src AS SELECT cid, {fold_sql('body')} AS body FROM search_chunks",  # noqa: S608 — constants only
    f"CREATE VIRTUAL TABLE search_fts USING fts5(body, content='search_fts_src', content_rowid='cid', tokenize='{FTS_TOKENIZE}')",
)
#: Created after the bulk load (which indexes with one `rebuild`): every later insert and
#: delete keeps the FTS index current in the same transaction.
_TRIGGERS = (
    (
        "CREATE TRIGGER search_chunks_ai AFTER INSERT ON search_chunks BEGIN "  # noqa: S608 — constants only
        f"INSERT INTO search_fts(rowid, body) VALUES (new.cid, {fold_sql('new.body')}); END"
    ),
    (
        "CREATE TRIGGER search_chunks_ad AFTER DELETE ON search_chunks BEGIN "  # noqa: S608 — constants only
        f"INSERT INTO search_fts(search_fts, rowid, body) VALUES ('delete', old.cid, {fold_sql('old.body')}); END"
    ),
)


@dataclass(frozen=True)
class BuildStats:
    files: int
    chunks: int


def _fts_integrity(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 'search_fts'").fetchone() == (1,):
        conn.execute("INSERT INTO search_fts(search_fts) VALUES ('integrity-check')")


def integrity_ok(path: Path) -> bool:
    """Whether the index file at ``path`` passes SQLite's and FTS5's integrity checks.

    Always on a fresh connection: on a long-lived reader the pragma reported a malformed
    FTS5 index after another connection's writes while a fresh one said `ok` (its cached
    FTS5 structure is stale for the pragma, not for queries; sqlite-search D7).
    """
    return sqlite_sidecar.integrity_ok(path, extra=_fts_integrity)


class SearchStore(SearchEmbeddings):
    """Owns search.sqlite: a writer connection and a reader connection."""

    @classmethod
    def open(cls, path: Path | str, *, cache: Path | None = None) -> SearchStore:
        """The index at ``path``, its embedding cache at ``cache`` (default: beside it)."""
        if str(path) == ":memory:":
            # One connection: a private in-memory database is per connection, and a
            # shared-cache one would lock tables instead of reading a snapshot.
            return cls(connect(":memory:"))
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        writer = connect(str(p))
        store = cls(connect(str(p)), writer, EmbeddingCache(cache or p.with_name(EMBED_CACHE_FILE)))
        store.path = p
        return store

    def is_built(self) -> bool:
        """Whether a build under the current model, dimension and schema finished.

        A marker, not a row count: an empty vault builds to zero rows and is still
        built, and an index built under another model is not.
        """
        row = self._row("SELECT value FROM search_meta WHERE key = 'built'")
        return row is not None and row[0] == BUILT_MARKER

    def build(self, vault: Path, schemas: dict[str, EntityType]) -> BuildStats:
        """Drop and rebuild the chunk index from the shared vault walk (idempotent).

        Lexical only: every row is written with ``emb = NULL`` and nothing loads the
        embedding model; :meth:`embed_pending` fills the vectors.

        One write transaction on the writer connection, so it may run in a worker thread
        while the event loop keeps reading: a reader sees the previous index or the
        finished one, never a dropped table.
        """
        started = time.time()
        rows: list[_Row] = []
        file_count = 0
        paths = list(iter_indexable(vault))
        # The build writes nothing, so one folder -> container cache holds for all of it; a reader per
        # file, so no document is kept after its rows are made.
        containers: dict[str, EntityURI | None] = {}
        for done, path in enumerate(paths, start=1):
            rel = str(path.relative_to(vault))
            file_rows = self._chunk_rows(vault, rel, schemas, VaultReader(vault, containers))
            if file_rows:
                file_count += 1
                rows.extend(file_rows)
            if self.progress is not None:
                self.progress(done, len(paths))

        with self._write() as con:
            con.execute("DROP TABLE IF EXISTS search_fts")
            con.execute("DROP VIEW IF EXISTS search_fts_src")
            con.execute("DROP TABLE IF EXISTS search_chunks")
            for ddl in _SCHEMA:
                con.execute(ddl)
            con.executemany(_INSERT, [r.values() for r in rows])
            con.execute("INSERT INTO search_fts(search_fts) VALUES ('rebuild')")
            for ddl in _TRIGGERS:
                con.execute(ddl)
            con.execute("INSERT OR REPLACE INTO search_meta VALUES ('built', ?)", [BUILT_MARKER])
            # The first full embedding pass after this build prunes the cache (`settle_cache`).
            con.execute("INSERT OR REPLACE INTO search_meta VALUES ('built_at', ?)", [repr(started)])
        # The build wrote the whole index through the WAL; fold it back so the WAL does
        # not stay the size of the index.
        with self._wlock:
            self._writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return BuildStats(files=file_count, chunks=len(rows))

    def _chunk_rows(self, vault: Path, rel: str, schemas: dict[str, EntityType], reader: VaultReader) -> list[_Row]:
        """The chunk rows of one file (:func:`~a2kay.services.search.index.chunk_rows.rows_of_file`), at this store's levels."""
        return rows_of_file(vault, rel, schemas, reader, self.levels)

    def update_file(self, vault: Path, rel: str, schemas: dict[str, EntityType]) -> None:
        """Replace just ``rel``'s chunks (delete + insert) in one transaction.

        A chunk whose embed text (header and body) is unchanged keeps its vector; the rest are ``emb = NULL``.

        The FTS triggers re-index exactly those rows, so the next read sees them — no
        dirty flag, no rebuild. Never embeds: ``embed_pending`` fills the vectors.

        No-op while the index is not built: the file is on disk, so the build reads it.
        """
        self.update_files(vault, [rel], schemas)

    def update_files(self, vault: Path, rels: Sequence[str], schemas: dict[str, EntityType], reader: VaultReader | None = None) -> None:
        """:meth:`update_file` for several files, in one transaction (a verb's files, or a slice of a reindex).

        ``reader`` is the batch's, shared with the other index, so a file is parsed once for both.
        """
        if not self.is_built():
            return
        reader = VaultReader(vault) if reader is None else reader
        rows = {rel: self._chunk_rows(vault, rel, schemas, reader) for rel in rels}
        with self._write() as con:
            for rel, file_rows in rows.items():
                kept = self._vectors_of(con, rel)
                con.execute("DELETE FROM search_chunks WHERE file = ?", [rel])
                con.executemany(_INSERT, [r.values() for r in file_rows])
                if kept:
                    self._restore_vectors(con, rel, kept)

    @staticmethod
    def _file_texts(con: sqlite3.Connection, rel: str, *, only_embedded: bool) -> list[tuple[int, str, bytes | None]]:
        marked = " AND c.emb IS NOT NULL" if only_embedded else ""
        rows: list[tuple[object, ...]] = con.execute(
            f"SELECT c.cid, c.body, c.type, c.title, p.title, c.heading, c.emb {_WITH_PARENT} WHERE c.file = ?{marked}",
            [rel],
        ).fetchall()
        return [
            (as_int(r[0]), embed_text(as_str(r[1]), header(as_text(r[2]), as_text(r[3]), as_text(r[4]), as_text(r[5]))), as_blob(r[6]))
            for r in rows
        ]

    def _vectors_of(self, con: sqlite3.Connection, rel: str) -> dict[str, bytes]:
        """The vector of each embedded chunk of ``rel``, by the exact text it was computed from."""
        return {text: emb for _cid, text, emb in self._file_texts(con, rel, only_embedded=True) if emb is not None}

    def _restore_vectors(self, con: sqlite3.Connection, rel: str, kept: dict[str, bytes]) -> None:
        """Give a rewritten file's chunks back the vector of any whose embed text (header and body) is unchanged."""
        con.executemany(
            "UPDATE search_chunks SET emb = ? WHERE cid = ?",
            [(kept[text], cid) for cid, text, _ in self._file_texts(con, rel, only_embedded=False) if text in kept],
        )

    def forget_files(self, is_gone: Callable[[str], bool]) -> None:
        """Drop the chunks of every file ``is_gone`` says is no longer in the vault: the end of a rebuild made file by file."""
        if not self.is_built():
            return
        gone = sorted(rel for rel in {str(r[0]) for r in self._rows("SELECT DISTINCT file FROM search_chunks")} if is_gone(rel))
        if gone:
            with self._write() as con:
                con.executemany("DELETE FROM search_chunks WHERE file = ?", [(rel,) for rel in gone])

    def mark_rebuilt(self) -> None:
        """Start a new embedding pass: the cache drops what it does not use once every chunk is embedded (as :meth:`build`)."""
        with self._write() as con:
            con.execute("INSERT OR REPLACE INTO search_meta VALUES ('built_at', ?)", [repr(time.time())])

    def restamp(self, levels: Mapping[str, int]) -> None:
        """Set the sensitivity of every chunk of each uri in ``levels`` (entity-sensitivity D4).

        The graph's derive pass hands over the levels that moved — a re-marked container
        moves every chunk under it, and no file of theirs is rewritten. A chunk keyed to an
        inline item takes its item's level, which is its owner's.
        """
        if not levels or not self.is_built():
            return
        with self._write() as con:
            con.executemany("UPDATE search_chunks SET sens = ? WHERE node_uri = ?", [(level, uri) for uri, level in levels.items()])

    def remove_file(self, rel: str) -> None:
        """Drop ``rel``'s chunks from the index (delete/move-away)."""
        self.remove_files([rel])

    def remove_files(self, rels: Sequence[str]) -> None:
        """Drop the chunks of every file in ``rels`` in one transaction (a container moved away with its children)."""
        if not rels or not self.is_built():
            return
        with self._write() as con:
            con.executemany("DELETE FROM search_chunks WHERE file = ?", [(rel,) for rel in rels])
