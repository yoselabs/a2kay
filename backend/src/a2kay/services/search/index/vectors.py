"""The embeddings of the search index: which chunks still wait for a vector, the vectors the cache holds, and how much is covered.

Split from :mod:`a2kay.services.search.index`. :class:`SearchEmbeddings` is the lexical-first half of the contract:
the build writes chunks with ``emb = NULL`` and never imports the embedding stack; ``embed_pending`` (or the warm
service, with the embedding off the loop) fills the vectors afterwards, entities first (:data:`EMBED_ORDER`), newest
first within each.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from a2kay.services.search import embed
from a2kay.services.search.index.conn import as_int, as_str, as_text, json_list, vec_bytes
from a2kay.services.search.index.reads import SearchReads
from a2kay.services.search.settings import SETTINGS

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.sliced import Breather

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


def _pending(r: Sequence[object]) -> Pending:
    """A pending chunk from a row of (cid, body, type, title, parent title, heading)."""
    return Pending(as_int(r[0]), as_str(r[1]), embed_text(as_str(r[1]), header(as_text(r[2]), as_text(r[3]), as_text(r[4]), as_text(r[5]))))


def header(kind: str | None, title: str | None, parent_title: str | None, heading: str | None) -> str:
    """A chunk's context header: what it is a part of, which its own text rarely says."""
    return " · ".join(p for p in (kind, title, parent_title, heading) if p)


def embed_text(body: str, ctx: str) -> str:
    """What gets embedded for a chunk: its body, under its context header when that is on."""
    return f"{ctx}\n{body}" if SETTINGS.ctx_prefix and ctx else body


class SearchEmbeddings(SearchReads):
    """What of the index is embedded, what is pending, and the cache the vectors come back from."""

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
        gone = self.cache.prune(unused_since=float(as_str(built[0])))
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
        texts = [embed_text(as_str(r[0]), header(as_text(r[1]), as_text(r[2]), as_text(r[3]), as_text(r[4]))) for r in rows]
        for i in range(0, len(texts), step):
            self.cache.get(embed.MODEL_NAME, texts[i : i + step])

    def headers(self, cids: Collection[int]) -> dict[int, str]:
        """Each chunk's context header: kind · title · parent title · heading path."""
        if not cids:
            return {}
        rows = self._rows(
            f"SELECT c.cid, c.type, c.title, p.title, c.heading {_WITH_PARENT} WHERE c.cid IN (SELECT value FROM json_each(?))",  # noqa: S608 — constants only
            [json_list(cids)],
        )
        return {as_int(r[0]): header(as_text(r[1]), as_text(r[2]), as_text(r[3]), as_text(r[4])) for r in rows}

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
            found: list[tuple[object, ...]] = con.execute(
                f"SELECT c.cid, c.body, c.type, c.title, p.title, c.heading {_WITH_PARENT} WHERE c.emb IS NULL AND c.cid IN ({marks})",
                [cid for cid, _text, _vector in rows],
            ).fetchall()
            current = {
                as_int(r[0]): embed_text(as_str(r[1]), header(as_text(r[2]), as_text(r[3]), as_text(r[4]), as_text(r[5]))) for r in found
            }
            landed = con.executemany(
                "UPDATE search_chunks SET emb = ? WHERE cid = ? AND emb IS NULL",
                [(vec_bytes(vector), cid) for cid, text, vector in rows if current.get(cid) == text],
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
