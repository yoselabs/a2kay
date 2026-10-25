"""Schema suggestions — where the vault says a field is missing.

A feature over the graph's tables, not a graph primitive: it owns its SQL, over the
connection the graph store shares (``GraphStore.connection``), and returns typed rows
rather than dicts keyed by SQL aliases. A renamed alias fails here, in this module's
tests, instead of on the wire (architecture review candidate 4).
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    import sqlite3
    from contextlib import AbstractContextManager


@dataclass(frozen=True)
class MentionCluster:
    """A ``(source type, target type)`` pair written in prose across many entities."""

    source_type: str
    target_type: str
    #: How many entities of ``source_type`` mention a ``target_type``.
    sources: int
    #: How many entities of ``source_type`` exist.
    of_type: int
    #: ``sources / of_type``.
    coverage: float
    mentions: int
    #: ``mentions / sources`` — near 1 is a relation in disguise; higher is prose.
    per_source: float


class SchemaSuggestions:
    """Read-only queries that point at schema the vault is missing."""

    def __init__(self, conn: sqlite3.Connection, lock: AbstractContextManager[object] | None = None) -> None:
        self._conn = conn
        #: The store's own lock (``GraphStore.exclusive``): this reads the shared connection beside a find's worker threads.
        self._lock = lock if lock is not None else contextlib.nullcontext()

    def mention_clusters(self, min_sources: int = 5) -> list[MentionCluster]:
        """Body mentions grouped by node type pair, minus what is already modelled.

        Finds the relations the schema has no field for. An author with nowhere to
        put a fact writes it in a sentence, so a `(source type, target type)` pair
        that recurs across many entities — each naming exactly ONE target — is a
        `1`/`0..1` relation in disguise. Ordinary prose cross-referencing has the
        same frequency but names several targets per source, which is why both
        ratios are returned and neither is collapsed into a score: telling those
        apart is a schema judgement, and this only says where to look.

        A pair that already has a typed edge between the same two entities is
        excluded — it IS modelled, and the body link is just restating it.
        `contained_in` and an owner's edge to its inline items do not count as
        modelled: both are derived (from the path, and from the owner's own
        frontmatter), never authored, so a child mentioning its own parent is still
        a candidate.
        """
        with self._lock:
            rows = self._conn.execute(
                """
            WITH population AS (
                SELECT type, count(*) AS n FROM node GROUP BY type
            ),
            per_source AS (
                SELECT s.type AS source_type, t.type AS target_type,
                       m.source_uri, count(DISTINCT m.target_uri) AS mentions  -- two spellings of one target are one
                FROM edge m
                JOIN node s ON s.uri = m.source_uri
                JOIN node t ON t.uri = m.target_uri
                WHERE m.edge_type = 'mention' AND m.target_uri IS NOT NULL
                  AND NOT EXISTS (
                      SELECT 1 FROM edge typed
                      WHERE typed.source_uri = m.source_uri
                        AND typed.target_uri = m.target_uri
                        AND typed.edge_type NOT IN ('mention', 'contained_in')
                        AND typed.origin <> 'derived'
                  )
                GROUP BY s.type, t.type, m.source_uri
            )
            SELECT p.source_type, p.target_type,
                   count(*) AS sources, population.n AS of_type,
                   round(count(*) * 1.0 / population.n, 2) AS coverage,
                   sum(p.mentions) AS mentions,
                   round(sum(p.mentions) * 1.0 / count(*), 2) AS per_source
            FROM per_source p
            JOIN population ON population.type = p.source_type
            GROUP BY p.source_type, p.target_type, population.n
            HAVING count(*) >= ?
            ORDER BY coverage DESC, per_source ASC, p.source_type, p.target_type
            """,
                [min_sources],
            ).fetchall()
        rows = cast("list[tuple[Any, ...]]", rows)
        return [
            MentionCluster(
                source_type=r[0],
                target_type=r[1],
                sources=int(r[2]),
                of_type=int(r[3]),
                coverage=float(r[4]),
                mentions=int(r[5]),
                per_source=float(r[6]),
            )
            for r in rows
        ]


__all__ = ["MentionCluster", "SchemaSuggestions"]
