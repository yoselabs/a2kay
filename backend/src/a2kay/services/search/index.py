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
"""

from __future__ import annotations

import json
import re
import sqlite3
import struct
import threading
import time
from collections import Counter
from dataclasses import dataclass, replace
from functools import cache
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

import sqlite_sidecar
import sqlite_vec
from anyembed import EmbeddingCache

from a2kay.core.attachments import attachments_dir
from a2kay.core.coerce import opt_str, str_seq
from a2kay.core.entity import parse_timestamp
from a2kay.core.sensitivity import rank
from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.asks import ASK_KIND
from a2kay.services.files.walk import VaultReader, entity_of, iter_indexable
from a2kay.services.graph.inline_index import InlineItem, inline_items
from a2kay.services.projection import readable
from a2kay.services.search import embed
from a2kay.services.search.chunk import chunk_markdown
from a2kay.services.search.fuzzy import SETTINGS
from a2kay.services.search.match import FTS_CONFIG, FTS_TOKENIZE, Tokens, boundary_pattern, fold_sql, fts_terms

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping, Sequence
    from contextlib import AbstractContextManager

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.sliced import Breather
    from a2kay.core.uri import EntityURI

    #: The graph's effective rank of each uri it holds (``GraphStore.levels``).
    LevelSource = Callable[[Sequence[str]], dict[str, int]]


#: Bump when the chunk table's shape or what goes into a chunk changes: the next open
#: then sees a stale marker and rebuilds.
# 7: a chunk inside a line too long for one read part names its own characters; 8: attachment text (ADR 0054);
# 9: recency (embed order, ADR 0073)
SCHEMA_VERSION = 9

#: What a built index was built with. The `(MODEL_NAME, EMBED_DIM)` pair is the
#: boundary `embed.py` names, and the tokenizer decides what a keyword matches; an index
#: built under another one is cold, and the cold path rebuilds it (sqlite-search D4).
BUILT_MARKER = f"{embed.MODEL_NAME}:{embed.EMBED_DIM}:{SCHEMA_VERSION}:{FTS_CONFIG}"

#: Rows embedded per batch. Small, so a writer waiting behind one waits briefly — and a
#: query embedding, which shares the model with the indexer, waits behind one batch.
EMBED_BATCH = 16

#: The embedding cache's file, beside ``search.sqlite``.
EMBED_CACHE_FILE = "embed-cache.sqlite"

#: The order chunks are embedded in: entities, then conversations, then docs, then markdown
#: no kind places (``type`` NULL). Conversations and docs are long and many; an entity is
#: what a fuzzy question is mostly about. An index expression, so the next batch is a
#: range read, not a sort of everything pending.
EMBED_ORDER = "(CASE WHEN type IS NULL THEN 3 WHEN type = 'doc' THEN 2 WHEN type = 'conversation' THEN 1 ELSE 0 END)"

#: Within a kind rank, the newest first (ADR 0073 clause 4): ``recency`` is the chunk's note's own latest date, else its file's
#: modified time, as epoch seconds; a chunk with neither (0) is last.
EMBED_RECENCY = "recency DESC"

#: Most terms an any-word query asks for: the rarest, as Lucene's MoreLikeThis does. FTS5
#: scores every matching row, and a whole document's common words match nearly all of
#: them (364 ms against 36 ms on DuckDB for a 4k-char text, sqlite-search D6).
LEX_TERMS = 25


@dataclass(frozen=True)
class _Row:
    """One chunk as written: whose it is, where, its text, and what its context header reads."""

    node_uri: str | None
    type_: str | None
    file: str
    line: int
    body: str
    #: The entity's title, on its chunks — what a chunk's context header names it by.
    title: str | None = None
    #: The entity a chunk's entity sits in (an inline item's owner, a decision's project).
    parent: str | None = None
    #: The headings above the chunk, ``" > "``-joined.
    heading: str | None = None
    #: The section ``read(ref, section)`` opens on it.
    section: str | None = None
    #: The owning entity's effective sensitivity rank (entity-sensitivity D4).
    sens: int = 0
    #: The attachment whose text the chunk is, read with ``attachment(format="text")`` (ADR 0054).
    attachment: str | None = None
    #: The owning note's recency, epoch seconds (see :func:`_recency`): what the embed order sorts a kind by.
    recency: float = 0.0

    def values(self) -> tuple[object, ...]:
        return (
            self.node_uri,
            self.type_,
            self.file,
            self.line,
            self.body,
            self.title,
            self.parent,
            self.heading,
            self.section,
            self.sens,
            self.attachment,
            self.recency,
        )


_INSERT = (
    "INSERT INTO search_chunks(node_uri, type, file, line, body, title, parent, heading, section, sens, attachment, recency) "
    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
)

#: A chunk's own row and the row carrying its parent's title (that entity's first titled chunk).
_WITH_PARENT = (
    "FROM search_chunks c LEFT JOIN search_chunks p "
    "ON p.cid = (SELECT min(cid) FROM search_chunks WHERE node_uri = c.parent AND title IS NOT NULL)"
)


@dataclass(frozen=True)
class Pending:
    """A chunk with no vector yet: what to embed, and the body a vector is stored against."""

    cid: int
    body: str
    #: ``body`` under its context header (kind · title · parent title · heading path).
    text: str


#: Texts read from the embedding cache per call in a restore: a rest falls between two calls.
_CACHE_READ = 100

#: How a chunk groups into a hit: its entity, or its file when it has none.
_GROUP = "coalesce(c.node_uri, c.file)"

#: Join the FTS hits to their chunk rows.
_FROM_MATCH = "FROM search_fts JOIN search_chunks c ON c.cid = search_fts.rowid WHERE search_fts MATCH ?"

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
class CachedSlice:
    """One read of the embedding cache for pending chunks: ``looked`` chunks asked about, the ``rows`` the cache gave back whole
    (for :meth:`SearchStore.fill`), and ``damaged`` cache rows that could not be used (counted, left pending)."""

    looked: int
    rows: list[tuple[int, str, list[float]]]
    damaged: int


@dataclass(frozen=True)
class Coverage:
    """How much of the index is embedded (ADR 0073 clause 2): ``total`` chunks, ``embedded`` of them with a vector,
    ``skipped`` without one because their kind is in ``embed_skip``, ``pending`` the rest (the pass still owes them)."""

    total: int
    embedded: int
    skipped: int
    pending: int

    @property
    def percent(self) -> int:
        """Whole percent of the chunks the pass owes (embedded plus pending) that have a vector; 100 when it owes none."""
        owed = self.embedded + self.pending
        return 100 if not owed else self.embedded * 100 // owed


@dataclass(frozen=True)
class BuildStats:
    files: int
    chunks: int


@dataclass(frozen=True)
class GroupMatch:
    """One entity (or non-entity file) that satisfied every constraint of a query.

    ``score`` sums each constraint's best BM25 score in the entity, ``best_cid`` is the
    chunk with the highest summed score, ``hits`` is how many of its chunks matched at
    least one constraint.
    """

    key: str
    best_cid: int
    score: float
    hits: int
    #: Its best chunks, best first: what a row shows as passages.
    top: tuple[int, ...] = ()


def _grouped(key: str, per_constraint: Sequence[dict[str, dict[int, float]]]) -> GroupMatch:
    """One group's match over the constraints it holds: each constraint's best score summed,
    its chunks ranked by their summed scores."""
    chunk_scores: dict[int, float] = {}
    for groups in per_constraint:
        for cid, score in groups[key].items():
            chunk_scores[cid] = chunk_scores.get(cid, 0.0) + score
    top = sorted(chunk_scores, key=lambda c: (-chunk_scores[c], c))
    score = sum(max(groups[key].values()) for groups in per_constraint)
    return GroupMatch(key=key, best_cid=top[0], score=score, hits=len(chunk_scores), top=tuple(top[:2]))


#: The fewest terms a text has for a partial match to mean anything: of two, "most" is both.
_PARTIAL_MIN_TERMS = 3


def _words(*names: str) -> frozenset[str]:
    folder = resources.files("a2kay.services.search")
    return frozenset(w for name in names for w in folder.joinpath(name).read_text(encoding="utf-8").split() if w)


@cache
def _function_words() -> frozenset[str]:
    """The English stopwords (the list DuckDB's FTS shipped with) and the Russian ones."""
    return _words("stopwords_en.txt", "stopwords_ru.txt")


@cache
def _question_words() -> frozenset[str]:
    """The verbs a question wraps its topic in ("what did we decide about", "что мы решили про")."""
    return _words("stopwords_question.txt")


def _stopwords(*texts: str) -> frozenset[str]:
    """The words a query drops before it counts terms: the function words and, when ``texts`` hold a
    word besides them, the question verbs. A lone "decided" is a word to look for, not boilerplate.
    The index keeps them all: a phrase matches as written."""
    every = _function_words() | _question_words()
    return every if any(fts_terms(t, every) for t in texts) else _function_words()


def _connect(target: str) -> sqlite3.Connection:
    """Autocommit (transactions are explicit), WAL, and sqlite-vec loaded."""
    try:
        return sqlite_sidecar.connect(target, extensions={"sqlite_vec": sqlite_vec.load})
    except sqlite_sidecar.ExtensionUnavailableError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "sqlite_vec"}) from exc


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


def _vec(vector: Sequence[float]) -> bytes:
    return sqlite_vec.serialize_float32(list(vector))


def _match_all(terms: Sequence[str]) -> str:
    """An FTS5 query requiring every term; each quoted so no term reads as syntax."""
    return " ".join(f'"{t}"' for t in terms)


def _match_any(terms: Sequence[str]) -> str:
    return " OR ".join(f'"{t}"' for t in terms)


def _phrase(terms: Sequence[str]) -> str:
    """An FTS5 phrase: the terms adjacent and in order."""
    return '"' + " ".join(terms) + '"'


@dataclass(frozen=True)
class _Reader:
    """A read connection and the lock held for one statement and its fetch; ``close`` takes it to wait for the statement."""

    conn: sqlite3.Connection
    lock: AbstractContextManager[object]
    #: The thread that reads through it; once that thread is gone nothing can, and the connection is closed.
    thread: threading.Thread | None = None


class SearchStore:
    """Owns search.sqlite: a writer connection and a reader connection."""

    def __init__(self, conn: sqlite3.Connection, writer: sqlite3.Connection | None = None, cache: EmbeddingCache | None = None) -> None:
        #: The reader. Every read path runs here; under WAL it never waits for the writer.
        self._conn = conn
        self._writer = writer or conn
        #: Vectors by (model, text), kept across rebuilds; ``None`` for an in-memory index.
        self.cache = cache
        self._wlock = threading.RLock()
        self._stem_lock = threading.Lock()
        self._rlock = threading.RLock()
        #: A reader connection per thread, and all of them, for closing (see `_reader`).
        self._local = threading.local()
        self._readers: list[_Reader] = []
        self._readers_lock = threading.Lock()
        self._closed = False
        #: The file this store lives in; ``None`` in memory (``derived_store``).
        self.path: Path | None = None
        # Asked before created: a second process opening the file while a build holds the
        # write lock must not wait for it just to learn the table is there.
        if not self._table_exists("search_meta"):
            self._writer.execute("CREATE TABLE IF NOT EXISTS search_meta(key TEXT PRIMARY KEY, value TEXT)")
        # Document counts per stem, for the capped any-word query. A temp table: on this
        # connection only, and creating it takes no lock on the index file.
        self._conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.search_vocab USING fts5vocab(main, search_fts, row)")
        #: The index tokenizer, porter included, run over a query's terms: the stem each is
        #: filed under, which `fts5vocab` counts (D6). Made on the first long query.
        self._stemmer: Tokens | None = None
        #: Where a chunk's sensitivity comes from: the graph, set at composition. Without
        #: one (a test's bare index) only the file's own mark and its kind's default count.
        self.levels: LevelSource | None = None
        #: Kinds the owner chose never to embed (lexical only), set at composition from the vault's config: their
        #: chunks are not pending and do not hold ``semantic`` at ``partial``.
        self.skip_kinds: frozenset[str] = frozenset()
        #: Told ``(done, total)`` files as a build walks the vault: serve's readiness stage
        #: (ADR 0066), set at composition. Called from the building thread.
        self.progress: Callable[[int, int], None] | None = None

    @classmethod
    def open(cls, path: Path | str, *, cache: Path | None = None) -> SearchStore:
        """The index at ``path``, its embedding cache at ``cache`` (default: beside it)."""
        if str(path) == ":memory:":
            # One connection: a private in-memory database is per connection, and a
            # shared-cache one would lock tables instead of reading a snapshot.
            return cls(_connect(":memory:"))
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        writer = _connect(str(p))
        store = cls(_connect(str(p)), writer, EmbeddingCache(cache or p.with_name(EMBED_CACHE_FILE)))
        store.path = p
        return store

    def close(self) -> None:
        """Waits for a read in a worker thread to finish its statement, then closes: closing a connection under a
        running statement crashes the process (a2kay-6x01.38). A read begun after this raises, it does not crash."""
        with self._wlock:
            self._closed = True
            if self.cache is not None:
                self.cache.close()
            if self._stemmer is not None:
                self._stemmer.close()
            if self._writer is not self._conn:
                self._writer.close()
            with self._readers_lock:
                readers = list(self._readers)
            for reader in readers:
                with reader.lock:
                    reader.conn.close()
            with self._rlock:
                self._conn.close()

    def _reader(self) -> _Reader:
        """The connection this thread reads through (a2kay-6x01.48).

        Finds read in worker threads, and two statements interleaved on one connection hand one query another's
        rows, so a thread reads through a connection of its own: reads run side by side (SQLite releases the GIL
        in a step), and the loop, which reads once per write, never waits for a worker's long scan. An index with
        no file (in memory, or built over a bare connection) has one connection for reads and writes alike,
        guarded by the write lock."""
        if self.path is None or self._writer is self._conn:
            return _Reader(self._conn, self._wlock if self._writer is self._conn else self._rlock)
        reader: _Reader | None = getattr(self._local, "reader", None)
        if reader is None:
            if self._closed:
                msg = "Cannot operate on a closed database."
                raise sqlite3.ProgrammingError(msg)
            reader = self._open_reader()
            self._drop_dead_readers()
            with self._readers_lock:
                if self._closed:  # closed while this connection was opening
                    reader.conn.close()
                    msg = "Cannot operate on a closed database."
                    raise sqlite3.ProgrammingError(msg)
                self._readers.append(reader)
            self._local.reader = reader
        return reader

    def _drop_dead_readers(self) -> None:
        """Closes the connection of every reader whose thread has ended: each ``asyncio.run`` has worker threads of
        its own, and a long-lived store would otherwise keep one open connection (and its file descriptors) per run."""
        with self._readers_lock:
            gone = [r for r in self._readers if r.thread is not None and not r.thread.is_alive()]
            self._readers = [r for r in self._readers if r not in gone]
        for reader in gone:
            with reader.lock:
                reader.conn.close()

    def open_readers(self) -> int:
        """How many per-thread reader connections are open now."""
        with self._readers_lock:
            return len(self._readers)

    def _open_reader(self) -> _Reader:
        assert self.path is not None  # noqa: S101 — `_reader` checked
        conn = _connect(str(self.path))
        conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.search_vocab USING fts5vocab(main, search_fts, row)")
        return _Reader(conn, threading.RLock(), threading.current_thread())

    def _rows(self, sql: str, params: Sequence[object] = ()) -> list[tuple[Any, ...]]:
        reader = self._reader()
        with reader.lock:
            return reader.conn.execute(sql, params).fetchall()

    def _row(self, sql: str, params: Sequence[object] = ()) -> tuple[Any, ...] | None:
        reader = self._reader()
        with reader.lock:
            return cast("tuple[Any, ...] | None", reader.conn.execute(sql, params).fetchone())

    # --- writes ---------------------------------------------------------------

    def _write(self) -> AbstractContextManager[sqlite3.Connection]:
        return sqlite_sidecar.transaction(self._writer, lock=self._wlock)

    def is_built(self) -> bool:
        """Whether a build under the current model, dimension and schema finished.

        A marker, not a row count: an empty vault builds to zero rows and is still
        built, and an index built under another model is not.
        """
        row = self._row("SELECT value FROM search_meta WHERE key = 'built'")
        return row is not None and row[0] == BUILT_MARKER

    def has_embeddings(self) -> bool:
        """Whether any chunk is embedded yet — if none is, a dense leg has nothing to rank."""
        if not self._table_exists():
            return False
        return self._row("SELECT EXISTS (SELECT 1 FROM search_chunks WHERE emb IS NOT NULL)") == (1,)

    def semantic(self) -> Literal["off", "partial"] | None:
        """How much of the index the dense leg can rank: ``off`` while no chunk is embedded, ``partial``
        while some are not, ``None`` once every one is (and for an index of no chunks)."""
        if not self._table_exists():
            return None
        if self._row(f"SELECT EXISTS (SELECT 1 FROM search_chunks WHERE emb IS NULL{self._skipping()})", self._skipped_params()) != (1,):  # noqa: S608 — constants only
            return None
        return "partial" if self.has_embeddings() else "off"

    def coverage(self, skipped: int | None = None) -> Coverage:
        """The embedded counts. ``embedded`` and the unembedded rest are one ``COUNT`` each over a partial index
        (``emb IS NOT NULL`` / ``emb IS NULL``, about 9 ms at 131k chunks); the ones a skipped kind accounts for need each row's
        kind, a scan (about 300 ms at 131k), so a caller that asks often passes the last :meth:`skipped_unembedded` it took."""
        if not self._table_exists():
            return Coverage(0, 0, 0, 0)
        embedded = self._count("SELECT count(*) FROM search_chunks WHERE emb IS NOT NULL")
        unembedded = self._count("SELECT count(*) FROM search_chunks WHERE emb IS NULL")
        skipped = self.skipped_unembedded() if skipped is None else min(skipped, unembedded)
        return Coverage(total=embedded + unembedded, embedded=embedded, skipped=skipped, pending=unembedded - skipped)

    def skipped_unembedded(self) -> int:
        """How many chunks have no vector because their kind is in :attr:`skip_kinds` (0 with no kind skipped, else a scan)."""
        if not self.skip_kinds or not self._table_exists():
            return 0
        marks = ",".join("?" * len(self.skip_kinds))
        return self._count(f"SELECT count(*) FROM search_chunks WHERE emb IS NULL AND type IN ({marks})", self._skipped_params())  # noqa: S608 — constants only

    def _count(self, sql: str, params: Sequence[object] = ()) -> int:
        row = self._row(sql, params)
        return int(row[0]) if row is not None else 0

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

    # --- embeddings, filled after the lexical build ------------------------

    def pending(self, limit: int, offset: int = 0) -> list[Pending]:
        """Up to ``limit`` chunks that have no embedding yet, in :data:`EMBED_ORDER`, each
        with the text to embed; ``offset`` steps over that many first (the ones a cache read left pending)."""
        if not self._table_exists():
            return []
        skip = self._skipping()
        rows = self._rows(
            f"WITH todo AS (SELECT cid, {EMBED_ORDER} AS rank, recency FROM search_chunks WHERE emb IS NULL{skip} "  # noqa: S608 — constants only
            f"ORDER BY {EMBED_ORDER}, {EMBED_RECENCY}, cid LIMIT ? OFFSET ?) "
            f"SELECT c.cid, c.body, c.type, c.title, p.title, c.heading {_WITH_PARENT} "
            "JOIN todo ON todo.cid = c.cid ORDER BY todo.rank, todo.recency DESC, c.cid",
            [*self._skipped_params(), limit, offset],
        )
        return [_pending(r) for r in rows]

    def _skipping(self) -> str:
        """SQL narrowing a ``emb IS NULL`` scan to the kinds that are embedded: nothing when no kind is skipped."""
        if not self.skip_kinds:
            return ""
        return f" AND (type IS NULL OR type NOT IN ({','.join('?' * len(self.skip_kinds))}))"

    def _skipped_params(self) -> list[str]:
        return sorted(self.skip_kinds)

    def vectors(self, todo: Sequence[Pending]) -> list[list[float]]:
        """Each pending chunk's vector: from the cache where it holds one, else embedded (and
        cached). Loads the model only for a miss; safe in a worker thread."""
        texts = [p.text for p in todo]
        # A chunk over the short embedder's limit goes to the long one, whole: the short limit
        # would cut it, and silently. One model, so one cache name for both.
        long = embed.over_limit(texts)
        out: list[list[float]] = [[] for _ in texts]
        for compute, wanted in ((embed.embed_documents, False), (embed.embed_long_documents, True)):
            picked = [i for i, is_long in enumerate(long) if is_long is wanted]
            if not picked:
                continue
            batch = [texts[i] for i in picked]
            vectors = compute(batch) if self.cache is None else self.cache.embed(embed.MODEL_NAME, batch, compute)
            for i, vector in zip(picked, vectors, strict=True):
                out[i] = vector
        return out

    def cached_vectors(self, limit: int, offset: int = 0, breather: Breather | None = None) -> CachedSlice:
        """Read the embedding cache for the next ``limit`` pending chunks (after ``offset``). Computes nothing and loads no
        model; safe in a worker thread. A row the cache cannot give back whole (a blob that does not unpack, a vector of
        another dimension) is skipped, counted in ``damaged`` and left pending, so the polite pass computes it. The rows go to
        :meth:`fill`, which lands each only on the text it was read for."""
        if self.cache is None:
            return CachedSlice(0, [], 0)
        todo = self.pending(limit, offset)
        rows: list[tuple[int, str, list[float]]] = []
        damaged = 0
        for i in range(0, len(todo), _CACHE_READ):
            part = todo[i : i + _CACHE_READ]
            read, unreadable = self._cache_read(part)
            damaged += unreadable
            for p, vector in zip(part, read, strict=True):
                if vector is None:
                    continue
                if len(vector) != embed.EMBED_DIM:
                    damaged += 1
                    continue
                rows.append((p.cid, p.text, vector))
            if breather is not None:
                breather.tick()  # unpacking vectors is pure Python holding the GIL: rest between reads so the loop answers
        return CachedSlice(len(todo), rows, damaged)

    def _cache_read(self, part: Sequence[Pending]) -> tuple[list[list[float] | None], int]:
        """The cache's vectors for ``part`` and how many it could not read: such a row is a miss, not an error for its neighbours."""
        assert self.cache is not None  # noqa: S101 — `cached_vectors` checked
        try:
            return self.cache.get(embed.MODEL_NAME, [p.text for p in part]), 0
        except (struct.error, ValueError):
            out: list[list[float] | None] = []
            bad = 0
            for p in part:
                try:
                    out.extend(self.cache.get(embed.MODEL_NAME, [p.text]))
                except (struct.error, ValueError):
                    out.append(None)
                    bad += 1
            return out, bad

    def settle_cache(self) -> int:
        """After the first full pass over a build, drop the cached vectors that pass did not
        use: the vault no longer has their text. Call when nothing is pending; returns how
        many rows went."""
        if self.cache is None or not self._table_exists():
            return 0
        built = self._row("SELECT value FROM search_meta WHERE key = 'built_at'")
        settled = self._row("SELECT value FROM search_meta WHERE key = 'cache_settled'")
        if built is None or (settled is not None and settled[0] == built[0]):
            return 0
        self._keep_skipped_vectors()
        gone = self.cache.prune(unused_since=float(built[0]))
        with self._write() as con:
            con.execute("INSERT OR REPLACE INTO search_meta VALUES ('cache_settled', ?)", [built[0]])
        return gone

    def _keep_skipped_vectors(self, step: int = 500) -> None:
        """Mark the cached vector of every skipped kind's chunk text used now, so the prune that follows a pass keeps it:
        a kind skipped today and un-skipped tomorrow is not embedded again."""
        if self.cache is None or not self.skip_kinds:
            return
        marks = ",".join("?" * len(self.skip_kinds))
        rows = self._rows(
            f"SELECT c.body, c.type, c.title, p.title, c.heading {_WITH_PARENT} WHERE c.type IN ({marks})",
            self._skipped_params(),
        )
        texts = [embed_text(str(r[0]), header(r[1], r[2], r[3], r[4])) for r in rows]
        for i in range(0, len(texts), step):
            self.cache.get(embed.MODEL_NAME, texts[i : i + step])

    def headers(self, cids: Collection[int]) -> dict[int, str]:
        """Each chunk's context header: kind · title · parent title · heading path."""
        if not cids:
            return {}
        rows = self._rows(
            f"SELECT c.cid, c.type, c.title, p.title, c.heading {_WITH_PARENT} WHERE c.cid IN (SELECT value FROM json_each(?))",  # noqa: S608 — constants only
            [_json_list(cids)],
        )
        return {int(r[0]): header(r[1], r[2], r[3], r[4]) for r in rows}

    def fill(self, rows: Sequence[tuple[int, str, list[float]]]) -> int:
        """Store ``(cid, text, vector)`` embeddings computed from :meth:`pending` rows (``text`` is its embed text).

        A cid freed by a delete may be handed to the next insert, and a retitle changes a chunk's
        header under the same body: a vector lands only on a row whose embed text, read here in the
        write transaction, is the one it was computed from. No FTS work: only ``emb`` changes. Returns how many landed.
        """
        if not rows:
            return 0
        with self._write() as con:
            marks = ",".join("?" * len(rows))
            found: list[tuple[Any, ...]] = con.execute(
                f"SELECT c.cid, c.body, c.type, c.title, p.title, c.heading {_WITH_PARENT} WHERE c.emb IS NULL AND c.cid IN ({marks})",
                [cid for cid, _text, _vector in rows],
            ).fetchall()
            current = {int(r[0]): embed_text(str(r[1]), header(r[2], r[3], r[4], r[5])) for r in found}
            landed = con.executemany(
                "UPDATE search_chunks SET emb = ? WHERE cid = ? AND emb IS NULL",
                [(_vec(vector), cid) for cid, text, vector in rows if current.get(cid) == text],
            ).rowcount
        return max(landed, 0)

    def embed_pending(self, batch: int = EMBED_BATCH) -> int:
        """Embed every row that has none, ``batch`` at a time; returns how many.

        The synchronous path, for a caller with no event loop to keep free
        (``admin.reindex``). Under ``serve`` the warm service runs the same three
        steps with the embedding off the loop.
        """
        done = 0
        while todo := self.pending(batch):
            vectors = self.vectors(todo)
            self.fill([(p.cid, p.text, vectors[i]) for i, p in enumerate(todo)])
            done += len(todo)
        self.settle_cache()
        return done

    # --- incremental updates (reindex-on-write) --------------------------

    def _table_exists(self, name: str = "search_chunks") -> bool:
        row = self._row("SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = ?", [name])
        return bool(row and row[0])

    def _chunk_rows(self, vault: Path, rel: str, schemas: dict[str, EntityType], reader: VaultReader) -> list[_Row]:
        """(node_uri, type_, file, line, text) rows for one file, or [] if unreadable/empty.

        Body chunks first, then — for a file that resolves as an entity (Round 5) —
        frontmatter chunks: one per inline item (carrying the item's own `node_uri`)
        and a title/aliases identity chunk (the entity's own `node_uri`). Shared by
        both the full build and the incremental `update_file` path (both route
        through here), so an a2kay-written entity's items are immediately searchable
        either way.
        """
        doc = reader.document(rel)
        if doc is None:
            return []
        # Non-entity markdown is still searchable — its chunks carry no `node_uri`.
        entity = entity_of(vault, rel, doc, schemas, reader.containers, read=reader.document)
        if entity is None:
            recency = _recency(vault / rel, doc.frontmatter, None)
            return [
                _Row(None, None, rel, c.line, c.text, heading=_path(c.headings), section=c.section, recency=recency)
                for c in chunk_markdown(doc.body)
            ]
        if entity.type in _UNSEARCHED_KINDS:
            return []
        node_uri = str(entity.ref)
        title = entity.title
        parent = str(entity.parent) if entity.parent is not None else None
        rows = [
            _Row(node_uri, entity.type, rel, c.line, c.text, title, parent, _path(c.headings), c.section)
            for c in chunk_markdown(entity.body)
        ]
        rows.extend(_frontmatter_chunk_rows(node_uri, entity.type, entity.fields, schemas.get(entity.type), rel, parent=parent))
        rows.extend(_attachment_rows(vault / rel, entity, rel, parent=parent))
        schema = schemas.get(entity.type)
        # The file's own mark and its kind's default, raised by what the graph derived for
        # the entity and its container: a new child of a restricted project is restricted
        # from its first row, whichever index ran first.
        recency = _recency(vault / rel, doc.frontmatter, schema)
        floor = max(rank(opt_str(entity.fields.get("sensitivity"))), rank(schema.sensitivity) if schema is not None else 0)
        uris = list({r.node_uri for r in rows if r.node_uri} | ({parent} if parent else set()))
        known: dict[str, int] = self.levels(uris) if self.levels is not None else {}
        level = max(floor, known.get(node_uri, 0), known.get(parent, 0) if parent else 0)
        # An inline item's row also takes its own node's level (a field declared sensitive).
        return [replace(r, sens=max(level, known.get(r.node_uri, 0) if r.node_uri else 0), recency=recency) for r in rows]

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
        rows: list[tuple[Any, ...]] = con.execute(
            f"SELECT c.cid, c.body, c.type, c.title, p.title, c.heading, c.emb {_WITH_PARENT} WHERE c.file = ?{marked}",
            [rel],
        ).fetchall()
        return [(int(r[0]), embed_text(str(r[1]), header(r[2], r[3], r[4], r[5])), r[6]) for r in rows]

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

    # --- read paths used by query.py -------------------------------------

    def lex_terms(self, query: str) -> list[str]:
        """The terms an any-word query of ``query`` asks for, in the order they occur.

        Every term when there are at most :data:`LEX_TERMS`; otherwise the
        :data:`LEX_TERMS` held by the fewest chunks (by stem), and none the index lacks.
        """
        terms = _unique(fts_terms(query, _stopwords(query)))
        if len(terms) <= LEX_TERMS or not self._table_exists("search_fts"):
            return terms
        with self._stem_lock:
            if self._stemmer is None:
                self._stemmer = Tokens(FTS_TOKENIZE)
        stems = {t: cut[0] for t, cut in zip(terms, self._stemmer.cut(terms), strict=True) if cut}
        docs: dict[str, int] = {}
        for stem in set(stems.values()):
            row = self._row("SELECT doc FROM temp.search_vocab WHERE term = ?", [stem])
            if row is not None:
                docs[stem] = int(row[0])
        present = [t for t in terms if t in stems and stems[t] in docs]
        keep = set(sorted(present, key=lambda t: docs[stems[t]])[:LEX_TERMS])
        return [t for t in terms if t in keep]

    def lex(
        self, query: str, n: int, *, visibility: Visibility, kinds: Collection[str] | None = None, within: Collection[str] | None = None
    ) -> list[tuple[int, float]]:
        """Top-``n`` any-word BM25 hits, optionally restricted to chunks of the named kinds.

        ``kinds`` exists for a caller that is looking for one kind of row and would
        otherwise have its hits crowded out of the top ``n`` by everything else —
        the evidence matcher wants assessment chunks only, and a document-text query
        returns mostly body chunks.
        """
        terms = self.lex_terms(query)
        if not terms or not self._table_exists():
            return []
        where, kind_params = _filter(kinds, visibility, within)
        rows = self._rows(
            f"SELECT c.cid, -bm25(search_fts) AS score {_FROM_MATCH}{where} ORDER BY score DESC, c.cid LIMIT ?",
            [_match_any(terms), *kind_params, n],
        )
        return [(r[0], r[1]) for r in rows]

    def lex_all(self, query: str, n: int, *, visibility: Visibility, within: Collection[str] | None = None) -> list[tuple[int, float]]:
        """Top-``n`` BM25 hits on chunks that hold every word of ``query`` — one passage, not
        one entity: a long document that holds the words in different sections is not here."""
        terms = _unique(fts_terms(query, _stopwords(query)))
        if not terms or not self._table_exists():
            return []
        where, params = _filter(None, visibility, within)
        rows = self._rows(
            f"SELECT c.cid, -bm25(search_fts) AS score {_FROM_MATCH}{where} ORDER BY score DESC, c.cid LIMIT ?",
            [_match_all(terms), *params, n],
        )
        return [(r[0], r[1]) for r in rows]

    @staticmethod
    def constraining(words: Sequence[str]) -> list[str]:
        """The ``words`` that narrow a search: a function word (``what``, ``is``) constrains nothing, so it is never the
        word a miss is blamed on (a2kay-6cwt readability run)."""
        stop = _stopwords(*words)
        return [w for w in words if fts_terms(w, stop)]

    def matches(
        self, words: Sequence[str], exact: Sequence[str], *, visibility: Visibility, kinds: Collection[str] | None = None
    ) -> list[GroupMatch]:
        """Every entity in which every word and every exact term occurs (grep -l -w).

        A word is a conjunctive, stemmed BM25 match. An exact term (an id, a date, a
        quoted phrase) is an FTS5 phrase, narrowed by a word-boundary regex over its
        candidates only. The AND is across the entity, not within one chunk: the words of
        "Fabrikam supported" may sit in two sections. Best score first; ties by key.
        """
        per_constraint = [groups for _, groups in self._constraints(words, exact, kinds=kinds, visibility=visibility)]
        if not per_constraint:
            return []
        keys = set(per_constraint[0]).intersection(*per_constraint[1:])
        out = [_grouped(key, per_constraint) for key in keys]
        out.sort(key=lambda m: (-m.score, m.key))
        return out

    def partial_matches(
        self, words: Sequence[str], exact: Sequence[str], *, visibility: Visibility
    ) -> list[tuple[GroupMatch, tuple[str, ...]]]:
        """The entities holding most of a text's terms but not all, each with the terms it lacks.

        Only for a text of three terms or more, and "most" is more than half: two of three,
        three of four or five. Fewest lacking first, then best score; ties by key. What a
        question that no entity holds whole ranks before anything only close in meaning.
        """
        found = self._constraints(words, exact, kinds=None, visibility=visibility)
        if len(found) < _PARTIAL_MIN_TERMS:
            return []
        least = len(found) // 2 + 1
        held = Counter(key for _, groups in found for key in groups)
        out = [
            (_grouped(key, [groups for _, groups in found if key in groups]), tuple(term for term, groups in found if key not in groups))
            for key, count in held.items()
            if least <= count < len(found)
        ]
        out.sort(key=lambda pair: (len(pair[1]), -pair[0].score, pair[0].key))
        return out

    def _constraints(
        self, words: Sequence[str], exact: Sequence[str], *, kinds: Collection[str] | None, visibility: Visibility
    ) -> list[tuple[str, dict[str, dict[int, float]]]]:
        """Each term of a text that constrains anything, with its matching chunks by group key."""
        if not self._table_exists():
            return []
        stop = _stopwords(*words)
        out: list[tuple[str, dict[str, dict[int, float]]]] = []
        for term in words:
            terms = fts_terms(term, stop)
            if terms:  # a stopword alone constrains nothing
                out.append((term, self._bm25_groups(_match_all(terms), kinds=kinds, visibility=visibility, pattern=None)))
        for term in exact:
            # Stopwords stay in a phrase: the index holds them, so `plan of record` is
            # matched as written, and the regex then only checks the boundaries.
            terms = fts_terms(term, ())
            if terms:
                out.append((term, self._bm25_groups(_phrase(terms), kinds=kinds, visibility=visibility, pattern=boundary_pattern(term))))
            else:
                out.append((term, self._scan_groups(term, kinds=kinds, visibility=visibility)))
        return out

    def lex_groups(self, query: str, n: int, *, visibility: Visibility, kinds: Collection[str] | None = None) -> list[GroupMatch]:
        """Top-``n`` entities by any-word BM25 ("more like this"), best chunk each."""
        terms = self.lex_terms(query)
        if not terms or not self._table_exists():
            return []
        where, kind_params = _filter(kinds, visibility)
        # SQLite's documented bare-column rule: with one max(), `cid` comes from the row
        # that holds it — DuckDB's arg_max(cid, score). MATERIALIZED keeps bm25() in
        # the MATCH query; flattened into the GROUP BY it has no FTS context.
        rows = self._rows(
            f"WITH hit AS MATERIALIZED (SELECT c.cid, {_GROUP} AS key, -bm25(search_fts) AS score {_FROM_MATCH}{where}) "  # noqa: S608 — constants and `?` placeholders only
            f"SELECT key, cid, max(score), count(*) FROM hit GROUP BY key ORDER BY max(score) DESC, key LIMIT ?",
            [_match_any(terms), *kind_params, n],
        )
        return [GroupMatch(key=r[0], best_cid=r[1], score=r[2], hits=r[3]) for r in rows]

    def keys_of(self, cids: Collection[int]) -> dict[int, str]:
        """The group key (entity, else file) of each chunk."""
        if not cids:
            return {}
        rows = self._rows(
            f"SELECT c.cid, {_GROUP} FROM search_chunks c WHERE c.cid IN (SELECT value FROM json_each(?))",  # noqa: S608 — `_GROUP` is a constant
            [_json_list(cids)],
        )
        return {r[0]: r[1] for r in rows}

    def cosine_by_key(self, qemb: list[float], keys: Collection[str], *, visibility: Visibility) -> dict[str, float]:
        """Each key's best chunk cosine to ``qemb`` — ranks a text tier semantically."""
        if not keys:
            return {}
        rows = self._rows(
            f"SELECT {_GROUP} AS key, max(1.0 - vec_distance_cosine(c.emb, ?)) FROM search_chunks c "  # noqa: S608 — constants only; values bind
            f"WHERE {_GROUP} IN (SELECT value FROM json_each(?)) AND c.emb IS NOT NULL AND c.sens <= ? GROUP BY key",
            [_vec(qemb), _json_list(keys), visibility.ceiling],
        )
        return {r[0]: r[1] for r in rows}

    def _bm25_groups(
        self, match: str, *, kinds: Collection[str] | None, visibility: Visibility, pattern: str | None
    ) -> dict[str, dict[int, float]]:
        """Chunks matching the FTS5 query ``match`` (and ``pattern``), by group key."""
        where, kind_params = _filter(kinds, visibility)
        body = ", c.body" if pattern is not None else ""
        rows = self._rows(
            f"SELECT c.cid, {_GROUP} AS key, -bm25(search_fts){body} {_FROM_MATCH}{where}",
            [match, *kind_params],
        )
        out: dict[str, dict[int, float]] = {}
        rx = _compiled(pattern) if pattern is not None else None
        for row in rows:
            if rx is not None and not rx.search(row[3]):
                continue
            out.setdefault(row[1], {})[row[0]] = float(row[2])
        return out

    def _scan_groups(self, term: str, *, kinds: Collection[str] | None, visibility: Visibility) -> dict[str, dict[int, float]]:
        """An exact term with no index terms at all: a filtered full scan."""
        where, kind_params = _filter(kinds, visibility)
        rows = self._rows(
            f"SELECT c.cid, {_GROUP} AS key, c.body FROM search_chunks c WHERE instr(lower(c.body), ?) > 0{where}",  # noqa: S608 — constants and `?` placeholders only
            [term.split(maxsplit=1)[0].lower(), *kind_params],
        )
        rx = _compiled(boundary_pattern(term))
        out: dict[str, dict[int, float]] = {}
        for cid, key, text in rows:
            if rx.search(text):
                out.setdefault(key, {})[cid] = 1.0
        return out

    def text_for(self, node_uri: str) -> str:
        """The indexed text of one entity's own chunks, joined (inline-item rows excluded).

        The evidence matcher queries WITH a document's text instead of once per open
        statement, so it needs that text back out of the index rather than re-reading
        and re-chunking the file.
        """
        if not self._table_exists():
            return ""
        rows = self._rows("SELECT body FROM search_chunks WHERE node_uri = ? ORDER BY cid", [node_uri])
        return "\n".join(str(r[0]) for r in rows if r[0])

    def vec(
        self,
        qemb: list[float],
        n: int,
        *,
        visibility: Visibility,
        kinds: Collection[str] | None = None,
        within: Collection[str] | None = None,
    ) -> list[tuple[int, float]]:
        """Top-``n`` chunks by cosine similarity. A chunk not embedded yet is not ranked
        here; the lexical leg still reaches it."""
        where, kind_params = _filter(kinds, visibility, within)
        rows = self._rows(
            f"SELECT c.cid, 1.0 - vec_distance_cosine(c.emb, ?) AS s FROM search_chunks c "  # noqa: S608 — `where` is `?` placeholders; values bind
            f"WHERE c.emb IS NOT NULL{where} ORDER BY s DESC LIMIT ?",
            [_vec(qemb), *kind_params, n],
        )
        return [(r[0], r[1]) for r in rows]

    def chunk(self, cid: int) -> dict[str, Any] | None:
        row = self._row("SELECT node_uri, type, file, line, body, section, attachment FROM search_chunks WHERE cid = ?", [cid])
        if row is None:
            return None
        return {
            "node_uri": row[0],
            "type_": row[1],
            "file": row[2],
            "line": row[3],
            "body": row[4],
            "section": row[5],
            "attachment": row[6],
        }

    def best_by_key(self, qemb: list[float] | None, keys: Collection[str], *, visibility: Visibility) -> dict[str, int]:
        """Each key's chunk nearest ``qemb``; without a vector (or an embedded chunk), its first chunk."""
        if not keys:
            return {}
        best: dict[str, tuple[float, int]] = {}
        if qemb is not None:
            rows = self._rows(
                f"SELECT {_GROUP} AS key, c.cid, 1.0 - vec_distance_cosine(c.emb, ?) FROM search_chunks c "  # noqa: S608 — constants only
                f"WHERE {_GROUP} IN (SELECT value FROM json_each(?)) AND c.emb IS NOT NULL AND c.sens <= ?",
                [_vec(qemb), _json_list(keys), visibility.ceiling],
            )
            for key, cid, sim in rows:
                if key not in best or float(sim) > best[key][0]:
                    best[key] = (float(sim), int(cid))
        out = {k: cid for k, (_s, cid) in best.items()}
        rest = [k for k in keys if k not in out]
        if rest:
            rows = self._rows(
                f"SELECT {_GROUP} AS key, min(c.cid) FROM search_chunks c WHERE {_GROUP} IN (SELECT value FROM json_each(?)) "  # noqa: S608 — constants only
                "AND c.sens <= ? GROUP BY key",
                [_json_list(rest), visibility.ceiling],
            )
            out.update({r[0]: int(r[1]) for r in rows})
        return out


@cache
def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


def _unique(terms: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(terms))


def _json_list(values: Collection[Any]) -> str:
    return json.dumps(list(values))


#: Kinds that are not knowledge: an ask is a question waiting for the owner (asks).
_UNSEARCHED_KINDS = frozenset({ASK_KIND})


def _pending(r: Sequence[Any]) -> Pending:
    """A pending chunk from a row of (cid, body, type, title, parent title, heading)."""
    return Pending(int(r[0]), str(r[1]), embed_text(str(r[1]), header(r[2], r[3], r[4], r[5])))


def _recency(path: Path, frontmatter: Mapping[str, Any], schema: EntityType | None) -> float:
    """How recent a note is, as epoch seconds: the later of its ``when`` (its kind's first dated ``time`` field, else
    ``created``) and ``updated``; the file's modified time when it carries neither, ``0`` when that cannot be read. Never later than now.

    A clone stamps every file with one checkout time, so the note's own dates come first; an a2kay write moves
    ``updated``, a hand edit of an undated note moves the file's time: either way the edit jumps the queue.
    """
    dated = [parse_timestamp(frontmatter.get(name)) for name in (schema.time_fields if schema is not None else ())]
    when = next((d for d in dated if d is not None), None) or parse_timestamp(frontmatter.get("created"))
    now = time.time()
    # Capped at now: a due or scheduled date lies ahead and must not pin its note first.
    stamps = [min(d.timestamp(), now) for d in (when, parse_timestamp(frontmatter.get("updated"))) if d is not None]
    if stamps:
        return max(stamps)
    try:
        return min(path.stat().st_mtime, now)
    except OSError:
        return 0.0


def _filter(kinds: Collection[str] | None, visibility: Visibility, within: Collection[str] | None = None) -> tuple[str, list[object]]:
    """``AND c.sens <= ?`` — every read is cut to what the caller may see before it is
    ranked (entity-sensitivity D7) — then ``AND c.type IN (...)`` when kinds are named, and
    the keys ``within`` names when a caller's filters already chose the entities."""
    where = " AND c.sens <= ?"
    params: list[object] = [visibility.ceiling]
    if kinds:
        where += f" AND c.type IN ({', '.join('?' * len(kinds))})"
        params.extend(kinds)
    if within is not None:
        where += f" AND {_GROUP} IN (SELECT value FROM json_each(?))"  # noqa: S608 — a constant; the keys bind
        params.append(_json_list(within))
    return where, params


def _frontmatter_chunk_rows(
    node_uri: str,
    type_: str | None,
    fm: dict[str, Any],
    schema: EntityType | None,
    rel: str,
    *,
    parent: str | None,
) -> list[_Row]:
    """Round 5 frontmatter chunks for one already-resolved entity.

    Inline-item chunks reuse the graph indexer's own parser (``inline_items`` from
    ``graph.inline_index`` — the single parse rule, not duplicated here), so a
    search hit never joins to an item node the graph indexer itself would not make.
    Each chunk is the item's key value, typed with its inline kind, and its ``quote`` when it
    holds one (an excerpt is found by its words, its key being only the record). The identity
    chunk (title + aliases) is written for every resolved entity.
    ``line`` is the frontmatter line (1): these rows join by ``node_uri``, not line.
    """
    rows: list[_Row] = []
    # An item's context is the entity that holds it.
    rows.extend(_Row(item.uri, item.kind, rel, 1, _item_text(item), parent=node_uri) for item in inline_items(node_uri, schema, fm))
    title = opt_str(fm.get("title"))
    aliases = str_seq(fm.get("aliases"))
    identity_text = "\n".join([title, *aliases] if title is not None else aliases)
    if identity_text.strip():
        rows.append(_Row(node_uri, type_, rel, 1, identity_text, title, parent))
    return rows


def _item_text(item: InlineItem) -> str:
    """What an inline item is searched by: its key value, then the quote it holds."""
    quote = item.values.get("quote")
    return f"{item.title}\n{quote.strip()}" if isinstance(quote, str) and quote.strip() else item.title


def _attachment_rows(path: Path, entity: Entity, rel: str, *, parent: str | None) -> list[_Row]:
    """The chunks of the entity's attachment text, under the entity (ADR 0054): each binary's
    projection and each prose file (a transcript), so a deck or a conversation is found by what it says."""
    if entity.meta is None or not entity.meta.attachments:
        return []
    folder = attachments_dir(path)
    node_uri = str(entity.ref)
    rows: list[_Row] = []
    for entry in entity.meta.attachments:
        text = readable(folder, entry)
        if text is None:
            continue
        rows.extend(
            _Row(node_uri, entity.type, rel, c.line, c.text, entity.title, parent, _path(c.headings), None, attachment=entry.name)
            for c in chunk_markdown(text)
        )
    return rows


def _path(headings: Sequence[str]) -> str | None:
    return " > ".join(headings) if headings else None


def header(kind: str | None, title: str | None, parent_title: str | None, heading: str | None) -> str:
    """A chunk's context header: what it is a part of, which its own text rarely says."""
    return " · ".join(p for p in (kind, title, parent_title, heading) if p)


def embed_text(body: str, ctx: str) -> str:
    """What gets embedded for a chunk: its body, under its context header when that is on."""
    return f"{ctx}\n{body}" if SETTINGS.ctx_prefix and ctx else body
