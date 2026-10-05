"""Native search index over SQLite (ADR 0023, sqlite-search).

One ``search.sqlite`` file in the derived-data dir, in WAL mode. Stores one row per
markdown chunk with the chunk body, an FTS5 index over it (BM25), and a local
embedding (a float32 blob, ranked by sqlite-vec's ``vec_distance_cosine`` scan — no
ANN index). Each chunk carries the owning entity's ``node_uri`` (when the file
classifies as an entity) so a hit joins logically to the graph.

The FTS5 table is an external-content index over ``search_chunks``, kept current by
an insert and a delete trigger. A write therefore re-indexes exactly the rows it
replaces, inside its own transaction: there is no dirty flag and no whole-index
rebuild on the next read.

Two connections: a writer (the build, per-file updates, embeddings — serialized by the
caller's write guard and a lock here) and a reader for everything else. Under WAL a
reader sees the last committed state and never waits for the writer, so a build in a
worker thread or another process's reader never sees half an index.

Lexical first (search-cold-start). ``build`` and ``update_file`` write chunks with
``emb = NULL`` and never import the embedding stack; ``embed_pending`` fills the
vectors afterwards.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from dataclasses import dataclass
from functools import cache
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import sqlite_vec

from a2kay.core.coerce import opt_str, str_seq
from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.asks import ASK_KIND
from a2kay.services.files.walk import entity_of, iter_indexable, read_document
from a2kay.services.graph_inline_index import inline_items
from a2kay.services.search import embed
from a2kay.services.search.chunk import chunk_markdown
from a2kay.services.search.match import FTS_TOKENIZE, boundary_pattern, fts_terms

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.schema import EntityType


#: Bump when the chunk table's shape or what goes into a chunk changes: the next open
#: then sees a stale marker and rebuilds.
SCHEMA_VERSION = 2

#: What a built index was built with. The `(MODEL_NAME, EMBED_DIM)` pair is the
#: boundary `embed.py` names, and the tokenizer decides what a keyword matches; an index
#: built under another one is cold, and the cold path rebuilds it (sqlite-search D4).
BUILT_MARKER = f"{embed.MODEL_NAME}:{embed.EMBED_DIM}:{SCHEMA_VERSION}:{FTS_TOKENIZE}"

#: Rows embedded per batch. Small, so a writer waiting behind one waits briefly.
EMBED_BATCH = 64

#: Most terms an any-word query asks for: the rarest, as Lucene's MoreLikeThis does. FTS5
#: scores every matching row, and a whole document's common words match nearly all of
#: them (364 ms against 36 ms on DuckDB for a 4k-char text, sqlite-search D6).
LEX_TERMS = 25

#: The primary result codes that mean the file itself is damaged. Busy and locked are
#: `OperationalError`s too — a subclass of `DatabaseError` — and are not damage.
_DAMAGE_CODES = frozenset({sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB})

_Row = tuple[str | None, str | None, str, int, str]

#: How a chunk groups into a hit: its entity, or its file when it has none.
_GROUP = "coalesce(c.node_uri, c.file)"

#: Join the FTS hits to their chunk rows.
_FROM_MATCH = "FROM search_fts JOIN search_chunks c ON c.cid = search_fts.rowid WHERE search_fts MATCH ?"

_SCHEMA = (
    # `emb` sits before `body`: a scan that reads only the vector (or asks whether it is
    # NULL) stops at the record header instead of walking a long body's overflow pages.
    "CREATE TABLE search_chunks(cid INTEGER PRIMARY KEY, node_uri TEXT, type TEXT, file TEXT NOT NULL, "
    "line INTEGER NOT NULL, emb BLOB, body TEXT NOT NULL)",
    "CREATE INDEX search_chunks_file ON search_chunks(file)",
    "CREATE INDEX search_chunks_key ON search_chunks(coalesce(node_uri, file))",
    "CREATE INDEX search_chunks_node ON search_chunks(node_uri)",
    "CREATE INDEX search_chunks_pending ON search_chunks(cid) WHERE emb IS NULL",
    "CREATE INDEX search_chunks_embedded ON search_chunks(cid) WHERE emb IS NOT NULL",
    f"CREATE VIRTUAL TABLE search_fts USING fts5(body, content='search_chunks', content_rowid='cid', tokenize='{FTS_TOKENIZE}')",
)
#: Created after the bulk load (which indexes with one `rebuild`): every later insert and
#: delete keeps the FTS index current in the same transaction.
_TRIGGERS = (
    "CREATE TRIGGER search_chunks_ai AFTER INSERT ON search_chunks BEGIN "
    "INSERT INTO search_fts(rowid, body) VALUES (new.cid, new.body); END",
    "CREATE TRIGGER search_chunks_ad AFTER DELETE ON search_chunks BEGIN "
    "INSERT INTO search_fts(search_fts, rowid, body) VALUES ('delete', old.cid, old.body); END",
)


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


@cache
def _stopwords() -> frozenset[str]:
    """The English stopword list a query drops (the one DuckDB's FTS shipped with)."""
    text = resources.files("a2kay.services.search").joinpath("stopwords_en.txt").read_text(encoding="utf-8")
    return frozenset(w for w in text.split() if w)


def _connect(target: str, *, uri: bool) -> sqlite3.Connection:
    """Autocommit (transactions are explicit), WAL, and sqlite-vec loaded."""
    conn = sqlite3.connect(target, uri=uri, check_same_thread=False, isolation_level=None, timeout=10.0)
    try:
        conn.enable_load_extension(True)  # noqa: FBT003 — stdlib positional flag
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)  # noqa: FBT003
    except (AttributeError, sqlite3.OperationalError) as exc:
        conn.close()
        msg = f"sqlite-vec could not be loaded (this Python's sqlite3 must allow extensions): {exc}"
        raise SearchAssetMissingError(msg, details={"asset": "sqlite_vec"}) from exc
    try:
        # The first statement that reads the file: one that is not a database fails here.
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def is_corruption(exc: BaseException) -> bool:
    """Whether ``exc`` says the SQLite file is damaged (corrupt, or not a database at all).

    Never a busy or locked database: those are `OperationalError`, a `DatabaseError`
    subclass, and waiting is their cure, not a rebuild.
    """
    code = cast("int | None", getattr(exc, "sqlite_errorcode", None)) if isinstance(exc, sqlite3.DatabaseError) else None
    return code is not None and code & 0xFF in _DAMAGE_CODES


def unreadable(path: Path) -> bool:
    """Whether a search file exists at ``path`` that SQLite cannot open as a database.

    A probe on a fresh connection, cheap enough for every start: it reads the header and
    the schema, not every page (that is :func:`integrity_ok`).
    """
    if not path.exists():
        return False
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return False
    try:
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.DatabaseError as exc:
        return is_corruption(exc)
    finally:
        conn.close()
    return False


def integrity_ok(path: Path) -> bool:
    """Whether the index file at ``path`` passes SQLite's and FTS5's integrity checks.

    Always on a fresh connection: on a long-lived reader the pragma reported a malformed
    FTS5 index after another connection's writes while a fresh one said `ok` (its cached
    FTS5 structure is stale for the pragma, not for queries; sqlite-search D7).
    """
    try:
        conn = sqlite3.connect(f"file:{path}?mode=rw", uri=True, isolation_level=None)
    except sqlite3.Error:
        return False
    try:
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            return False
        if conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 'search_fts'").fetchone() == (1,):
            conn.execute("INSERT INTO search_fts(search_fts) VALUES ('integrity-check')")
    except sqlite3.Error:
        return False
    finally:
        conn.close()
    return True


class _Stemmer:
    """FTS5's own tokenizer, run over a few terms: the stem the index files each under.

    A private in-memory database, so it never touches the index file or its locks. Query
    terms are as written and ``fts5vocab`` counts stems; this is the bridge (D6).
    """

    def __init__(self) -> None:
        self._conn = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
        self._conn.execute(f"CREATE VIRTUAL TABLE tok USING fts5(body, tokenize='{FTS_TOKENIZE}')")
        self._conn.execute("CREATE VIRTUAL TABLE tok_vocab USING fts5vocab(tok, instance)")
        self._lock = threading.Lock()

    def stems(self, terms: Sequence[str]) -> dict[str, str]:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.executemany("INSERT INTO tok(rowid, body) VALUES (?, ?)", list(enumerate(terms)))
                rows = cast("list[tuple[int, str]]", self._conn.execute("SELECT doc, term FROM tok_vocab ORDER BY doc, offset").fetchall())
            finally:
                self._conn.execute("ROLLBACK")
        out: dict[str, str] = {}
        for doc, term in rows:
            out.setdefault(terms[doc], term)
        return out

    def close(self) -> None:
        self._conn.close()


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


class SearchStore:
    """Owns search.sqlite: a writer connection and a reader connection."""

    def __init__(self, conn: sqlite3.Connection, writer: sqlite3.Connection | None = None) -> None:
        #: The reader. Every read path runs here; under WAL it never waits for the writer.
        self._conn = conn
        self._writer = writer or conn
        self._wlock = threading.RLock()
        #: The file this store lives in; ``None`` in memory (``derived_store``).
        self.path: Path | None = None
        # Asked before created: a second process opening the file while a build holds the
        # write lock must not wait for it just to learn the table is there.
        if not self._table_exists("search_meta"):
            self._writer.execute("CREATE TABLE IF NOT EXISTS search_meta(key TEXT PRIMARY KEY, value TEXT)")
        # Document counts per stem, for the capped any-word query. A temp table: on this
        # connection only, and creating it takes no lock on the index file.
        self._conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.search_vocab USING fts5vocab(main, search_fts, row)")
        self._stemmer: _Stemmer | None = None

    @classmethod
    def open(cls, path: Path | str) -> SearchStore:
        if str(path) == ":memory:":
            # One connection: a private in-memory database is per connection, and a
            # shared-cache one would lock tables instead of reading a snapshot.
            return cls(_connect(":memory:", uri=False))
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        writer = _connect(str(p), uri=False)
        store = cls(_connect(str(p), uri=False), writer)
        store.path = p
        return store

    def close(self) -> None:
        if self._stemmer is not None:
            self._stemmer.close()
        if self._writer is not self._conn:
            self._writer.close()
        self._conn.close()

    def _rows(self, sql: str, params: Sequence[object] = ()) -> list[tuple[Any, ...]]:
        return self._conn.execute(sql, params).fetchall()

    def _row(self, sql: str, params: Sequence[object] = ()) -> tuple[Any, ...] | None:
        return cast("tuple[Any, ...] | None", self._conn.execute(sql, params).fetchone())

    # --- writes ---------------------------------------------------------------

    def _write(self) -> _Txn:
        return _Txn(self._writer, self._wlock)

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

    def build(self, vault: Path, schemas: dict[str, EntityType]) -> BuildStats:
        """Drop and rebuild the chunk index from the shared vault walk (idempotent).

        Lexical only: every row is written with ``emb = NULL`` and nothing loads the
        embedding model; :meth:`embed_pending` fills the vectors.

        One write transaction on the writer connection, so it may run in a worker thread
        while the event loop keeps reading: a reader sees the previous index or the
        finished one, never a dropped table.
        """
        rows: list[_Row] = []
        file_count = 0
        for path in iter_indexable(vault):
            rel = str(path.relative_to(vault))
            file_rows = self._chunk_rows(vault, rel, schemas)
            if file_rows:
                file_count += 1
                rows.extend(file_rows)

        with self._write() as con:
            con.execute("DROP TABLE IF EXISTS search_fts")
            con.execute("DROP TABLE IF EXISTS search_chunks")
            for ddl in _SCHEMA:
                con.execute(ddl)
            con.executemany("INSERT INTO search_chunks(node_uri, type, file, line, body) VALUES (?,?,?,?,?)", rows)
            con.execute("INSERT INTO search_fts(search_fts) VALUES ('rebuild')")
            for ddl in _TRIGGERS:
                con.execute(ddl)
            con.execute("INSERT OR REPLACE INTO search_meta VALUES ('built', ?)", [BUILT_MARKER])
        # The build wrote the whole index through the WAL; fold it back so the WAL does
        # not stay the size of the index.
        with self._wlock:
            self._writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return BuildStats(files=file_count, chunks=len(rows))

    # --- embeddings, filled after the lexical build ------------------------

    def pending(self, limit: int) -> list[tuple[int, str]]:
        """Up to ``limit`` ``(cid, body)`` rows that have no embedding yet."""
        if not self._table_exists():
            return []
        rows = self._rows("SELECT cid, body FROM search_chunks WHERE emb IS NULL ORDER BY cid LIMIT ?", [limit])
        return [(int(r[0]), str(r[1])) for r in rows]

    def fill(self, rows: Sequence[tuple[int, str, list[float]]]) -> None:
        """Store ``(cid, body, vector)`` embeddings computed from :meth:`pending` rows.

        Matches the body as well as the cid. A cid freed by a delete may be handed to the
        next insert; a vector lands only on a row holding the text it was computed from.
        No FTS work: only ``emb`` changes, and the FTS triggers fire on insert and delete.
        """
        if not rows:
            return
        with self._write() as con:
            con.executemany(
                "UPDATE search_chunks SET emb = ? WHERE cid = ? AND body = ? AND emb IS NULL",
                [(_vec(vector), cid, body) for cid, body, vector in rows],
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
        row = self._row("SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = ?", [name])
        return bool(row and row[0])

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
        """Replace just ``rel``'s chunks (delete + insert, ``emb = NULL``) in one transaction.

        The FTS triggers re-index exactly those rows, so the next read sees them — no
        dirty flag, no rebuild. Never embeds: ``embed_pending`` fills the vectors.

        No-op while the index is not built: the file is on disk, so the build reads it.
        """
        if not self.is_built():
            return
        rows = self._chunk_rows(vault, rel, schemas)
        with self._write() as con:
            con.execute("DELETE FROM search_chunks WHERE file = ?", [rel])
            con.executemany("INSERT INTO search_chunks(node_uri, type, file, line, body) VALUES (?,?,?,?,?)", rows)

    def remove_file(self, rel: str) -> None:
        """Drop ``rel``'s chunks from the index (delete/move-away)."""
        if not self.is_built():
            return
        with self._write() as con:
            con.execute("DELETE FROM search_chunks WHERE file = ?", [rel])

    # --- read paths used by query.py -------------------------------------

    def lex_terms(self, query: str) -> list[str]:
        """The terms an any-word query of ``query`` asks for, in the order they occur.

        Every term when there are at most :data:`LEX_TERMS`; otherwise the
        :data:`LEX_TERMS` held by the fewest chunks (by stem), and none the index lacks.
        """
        terms = _unique(fts_terms(query, _stopwords()))
        if len(terms) <= LEX_TERMS or not self._table_exists("search_fts"):
            return terms
        if self._stemmer is None:
            self._stemmer = _Stemmer()
        stems = self._stemmer.stems(terms)
        docs: dict[str, int] = {}
        for stem in set(stems.values()):
            row = self._row("SELECT doc FROM temp.search_vocab WHERE term = ?", [stem])
            if row is not None:
                docs[stem] = int(row[0])
        present = [t for t in terms if t in stems and stems[t] in docs]
        keep = set(sorted(present, key=lambda t: docs[stems[t]])[:LEX_TERMS])
        return [t for t in terms if t in keep]

    def lex(self, query: str, n: int, *, kinds: Collection[str] | None = None) -> list[tuple[int, float]]:
        """Top-``n`` any-word BM25 hits, optionally restricted to chunks of the named kinds.

        ``kinds`` exists for a caller that is looking for one kind of row and would
        otherwise have its hits crowded out of the top ``n`` by everything else —
        the evidence matcher wants claim chunks only, and a document-text query
        returns mostly body chunks.
        """
        terms = self.lex_terms(query)
        if not terms or not self._table_exists():
            return []
        where, kind_params = _kind_filter(kinds)
        rows = self._rows(
            f"SELECT c.cid, -bm25(search_fts) AS score {_FROM_MATCH}{where} ORDER BY score DESC LIMIT ?",
            [_match_any(terms), *kind_params, n],
        )
        return [(r[0], r[1]) for r in rows]

    def matches(self, words: Sequence[str], exact: Sequence[str], *, kinds: Collection[str] | None = None) -> list[GroupMatch]:
        """Every entity in which every word and every exact term occurs (grep -l -w).

        A word is a conjunctive, stemmed BM25 match. An exact term (an id, a date, a
        quoted phrase) is an FTS5 phrase, narrowed by a word-boundary regex over its
        candidates only. The AND is across the entity, not within one chunk: the words of
        "Fabrikam supported" may sit in two sections. Best score first; ties by key.
        """
        if not self._table_exists():
            return []
        stop = _stopwords()
        per_constraint: list[dict[str, dict[int, float]]] = []
        for term in words:
            terms = fts_terms(term, stop)
            if terms:  # a stopword alone constrains nothing
                per_constraint.append(self._bm25_groups(_match_all(terms), kinds=kinds, pattern=None))
        for term in exact:
            # Stopwords stay in a phrase: the index holds them, so `plan of record` is
            # matched as written, and the regex then only checks the boundaries.
            terms = fts_terms(term, ())
            if terms:
                per_constraint.append(self._bm25_groups(_phrase(terms), kinds=kinds, pattern=boundary_pattern(term)))
            else:
                per_constraint.append(self._scan_groups(term, kinds=kinds))
        if not per_constraint:
            return []
        keys = set(per_constraint[0]).intersection(*per_constraint[1:])
        out: list[GroupMatch] = []
        for key in keys:
            chunk_scores: dict[int, float] = {}
            for groups in per_constraint:
                for cid, score in groups[key].items():
                    chunk_scores[cid] = chunk_scores.get(cid, 0.0) + score
            best_cid = max(chunk_scores, key=lambda c: (chunk_scores[c], -c))
            score = sum(max(groups[key].values()) for groups in per_constraint)
            out.append(GroupMatch(key=key, best_cid=best_cid, score=score, hits=len(chunk_scores)))
        out.sort(key=lambda m: (-m.score, m.key))
        return out

    def lex_groups(self, query: str, n: int, *, kinds: Collection[str] | None = None) -> list[GroupMatch]:
        """Top-``n`` entities by any-word BM25 ("more like this"), best chunk each."""
        terms = self.lex_terms(query)
        if not terms or not self._table_exists():
            return []
        where, kind_params = _kind_filter(kinds)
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

    def cosine_by_key(self, qemb: list[float], keys: Collection[str]) -> dict[str, float]:
        """Each key's best chunk cosine to ``qemb`` — ranks a text tier semantically."""
        if not keys:
            return {}
        rows = self._rows(
            f"SELECT {_GROUP} AS key, max(1.0 - vec_distance_cosine(c.emb, ?)) FROM search_chunks c "  # noqa: S608 — constants only; values bind
            f"WHERE {_GROUP} IN (SELECT value FROM json_each(?)) AND c.emb IS NOT NULL GROUP BY key",
            [_vec(qemb), _json_list(keys)],
        )
        return {r[0]: r[1] for r in rows}

    def _bm25_groups(self, match: str, *, kinds: Collection[str] | None, pattern: str | None) -> dict[str, dict[int, float]]:
        """Chunks matching the FTS5 query ``match`` (and ``pattern``), by group key."""
        where, kind_params = _kind_filter(kinds)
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

    def _scan_groups(self, term: str, *, kinds: Collection[str] | None) -> dict[str, dict[int, float]]:
        """An exact term with no index terms at all: a filtered full scan."""
        where, kind_params = _kind_filter(kinds)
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

    def vec(self, qemb: list[float], n: int, *, kinds: Collection[str] | None = None) -> list[tuple[int, float]]:
        """Top-``n`` chunks by cosine similarity. A chunk not embedded yet is not ranked
        here; the lexical leg still reaches it."""
        where, kind_params = _kind_filter(kinds)
        rows = self._rows(
            f"SELECT c.cid, 1.0 - vec_distance_cosine(c.emb, ?) AS s FROM search_chunks c "  # noqa: S608 — `where` is `?` placeholders; values bind
            f"WHERE c.emb IS NOT NULL{where} ORDER BY s DESC LIMIT ?",
            [_vec(qemb), *kind_params, n],
        )
        return [(r[0], r[1]) for r in rows]

    def chunk(self, cid: int) -> dict[str, Any] | None:
        row = self._row("SELECT node_uri, type, file, line, body FROM search_chunks WHERE cid = ?", [cid])
        if row is None:
            return None
        return {"node_uri": row[0], "type_": row[1], "file": row[2], "line": row[3], "body": row[4]}


class _Txn:
    """``BEGIN IMMEDIATE`` … ``COMMIT`` on the writer, under the writer lock; rolls back on error."""

    def __init__(self, conn: sqlite3.Connection, lock: threading.RLock) -> None:
        self._conn = conn
        self._lock = lock

    def __enter__(self) -> sqlite3.Connection:
        self._lock.acquire()
        try:
            self._conn.execute("BEGIN IMMEDIATE")
        except BaseException:
            self._lock.release()
            raise
        return self._conn

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        try:
            self._conn.execute("ROLLBACK" if exc_type is not None else "COMMIT")
        finally:
            self._lock.release()


@cache
def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


def _unique(terms: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(terms))


def _json_list(values: Collection[Any]) -> str:
    return json.dumps(list(values))


#: Kinds that are not knowledge: an ask is a question waiting for the owner (asks).
_UNSEARCHED_KINDS = frozenset({ASK_KIND})


def _kind_filter(kinds: Collection[str] | None) -> tuple[str, list[str]]:
    """An ``AND c.type IN (...)`` clause and its binds; empty when every kind is wanted."""
    if not kinds:
        return "", []
    return f" AND c.type IN ({', '.join('?' * len(kinds))})", list(kinds)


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
