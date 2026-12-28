from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    import sqlite3
    from contextlib import AbstractContextManager


@dataclass(frozen=True)
class MentionCluster:
    """A ``(source type, target type)`` pair written in prose across many entities."""

    source_type: str
    target_type: str
    sources: int
    of_type: int
    coverage: float
    mentions: int
    per_source: float


class SchemaSuggestions:
    def __init__(self, conn: sqlite3.Connection, lock: AbstractContextManager[object] | None = None) -> None:
        self._conn = conn
        self._lock = lock if lock is not None else contextlib.nullcontext()

    def mention_clusters(self, min_sources: int = 5) -> list[MentionCluster]:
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
        rows = cast("list[tuple[str, str, int, int, float, int, float]]", rows)
        return [
            MentionCluster(
                source_type=r[0],
                target_type=r[1],
                sources=r[2],
                of_type=r[3],
                coverage=r[4],
                mentions=r[5],
                per_source=r[6],
            )
            for r in rows
        ]


__all__ = ["MentionCluster", "SchemaSuggestions"]
