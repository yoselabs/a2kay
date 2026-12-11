"""The grouped reads behind the owner's dashboard: what the vault holds, how linked it is, and when."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.graph.store.base import StoreBase, whole
from a2kay.services.graph.store.model import CONTAINED_IN, Activity, Overview, OverviewNode
from a2kay.services.graph.store.sql import JSON_LIST, as_json

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.core.sensitivity import Visibility


class DashboardStore(StoreBase):
    """Counts and links over the whole graph, from SQL rather than the rows."""

    @whole
    def activity(self, *, since: str, today: str, visibility: Visibility) -> Activity:
        """File entities counted per kind, and by the day of their last write per day from ``since`` ("2026-01-01") and per
        month throughout.

        A write is the entity's ``updated`` stamp, else its ``created`` (never the kind's own time field: a task's ``due`` is
        no write). Days are the stamps' own UTC days. A stamp after ``today`` (a clock that ran ahead, a hand-edited file) counts
        on ``today``: a write is never dropped and never lies in the future. An entity with neither stamp has no write day.
        Three grouped reads of one snapshot: the dashboard's tiles, heatmap and growth, from SQL rather than the rows.
        Derived inline nodes are left out, like the recent list.
        """
        base = "FROM node WHERE derived_from IS NULL AND sensitivity_eff <= ?"
        kinds = dict(self._all(tuple[str, int], f"SELECT type, count(*) {base} GROUP BY type", [visibility.ceiling]))
        written = (
            "FROM (SELECT n.type AS type, MIN(substr(COALESCE(u.value, c.value), 1, 10), ?) AS day FROM node n "
            "LEFT JOIN node_prop u ON u.node_uri = n.uri AND u.key = 'updated' "
            "LEFT JOIN node_prop c ON c.node_uri = n.uri AND c.key = 'created' "
            "WHERE n.derived_from IS NULL AND n.sensitivity_eff <= ?) WHERE day IS NOT NULL"
        )
        days: dict[str, dict[str, int]] = {}
        for day, kind, n in self._all(
            tuple[str, str, int],
            f"SELECT day, type, count(*) {written} AND day >= ? GROUP BY 1, 2",
            [today, visibility.ceiling, since],
        ):
            days.setdefault(day, {})[kind] = n
        months: dict[str, dict[str, int]] = {}
        for month, kind, n in self._all(
            tuple[str, str, int],
            f"SELECT substr(day, 1, 7), type, count(*) {written} GROUP BY 1, 2",
            [today, visibility.ceiling],
        ):
            months.setdefault(month, {})[kind] = n
        return Activity(kinds=kinds, days=days, months=months)

    @whole
    def overview(
        self,
        *,
        kinds: Sequence[str] | None,
        since: str | None,
        until: str | None,
        min_degree: int,
        limit: int,
        visibility: Visibility,
    ) -> Overview:
        """The ``limit`` most linked file entities among those of ``kinds`` whose own time falls in ``since``..``until``
        (days, both ends in) and that have at least ``min_degree`` links, with the links among them.

        A link runs between two file entities: an inline item counts as the file it sits in, structure
        (``contained_in``) and a reference with nothing at its far end are not links. Degree is counted over the whole
        vault, so a filter chooses what to show and never changes how linked a thing is.
        """
        links = f"""
            WITH link AS (
                SELECT DISTINCT COALESCE(s.derived_from, s.uri) AS a, COALESCE(t.derived_from, t.uri) AS b, e.edge_type AS kind
                FROM edge e
                JOIN node s ON s.uri = e.source_uri
                JOIN node t ON t.uri = e.target_uri
                WHERE e.edge_type <> '{CONTAINED_IN}' AND s.sensitivity_eff <= ? AND t.sensitivity_eff <= ?
            )
        """  # noqa: S608 — a constant edge type; every value binds
        narrow = ""
        args: list[object] = [visibility.ceiling, visibility.ceiling, visibility.ceiling, min_degree]
        if kinds is not None:
            narrow += f" AND n.type IN {JSON_LIST}"
            args.append(as_json(kinds))
        if since is not None:
            narrow += " AND substr(n.when_lo, 1, 10) >= ?"
            args.append(since)
        if until is not None:
            narrow += " AND substr(n.when_lo, 1, 10) <= ?"
            args.append(until)
        rows = self._all(
            tuple[str, str, int, str | None],
            f"""{links}
            , deg AS (
                SELECT u, count(*) AS d
                FROM (SELECT a AS u FROM link WHERE a <> b UNION ALL SELECT b FROM link WHERE a <> b)
                GROUP BY u
            )
            SELECT n.uri, COALESCE(NULLIF(n.title, ''), n.id), deg.d, substr(n.when_lo, 1, 10)
            FROM deg JOIN node n ON n.uri = deg.u
            WHERE n.derived_from IS NULL AND n.sensitivity_eff <= ? AND deg.d >= ?{narrow}
            ORDER BY deg.d DESC, n.uri LIMIT ?
            """,  # noqa: S608 — constant fragments; every value binds
            [*args, limit + 1],
        )
        nodes = [OverviewNode(u, t, d, w or None) for u, t, d, w in rows[:limit]]
        edges = self._all(
            tuple[str, str, str],
            f"{links} SELECT a, b, kind FROM link WHERE a <> b AND a IN {JSON_LIST} AND b IN {JSON_LIST}",  # noqa: S608
            [visibility.ceiling, visibility.ceiling, as_json(n.uri for n in nodes), as_json(n.uri for n in nodes)],
        )
        return Overview(nodes, edges, truncated=len(rows) > limit)

    @whole
    def kind_links(self, *, visibility: Visibility, until: str | None = None) -> dict[tuple[str, str], int]:
        """How many bound references run from one kind to another, as ``(source kind, target kind) → count``.

        An inline item counts as the kind of the file it sits in. A reference with no node at its far end is no link.
        With ``until`` ("2026-07-06") only links between entities whose own time is on or before that day count: the
        vault as it was. One grouped read, for the owner's map of the vault.
        """
        as_of, args = self._as_of(until, "so", "s", "to_", "t")
        rows = self._all(
            tuple[str, str, int],
            f"""
            SELECT COALESCE(so.type, s.type), COALESCE(to_.type, t.type), count(*)
            FROM edge e
            JOIN node s ON s.uri = e.source_uri
            JOIN node t ON t.uri = e.target_uri
            LEFT JOIN node so ON so.uri = s.derived_from
            LEFT JOIN node to_ ON to_.uri = t.derived_from
            WHERE s.sensitivity_eff <= ? AND t.sensitivity_eff <= ?{as_of}
            GROUP BY 1, 2
            """,  # noqa: S608 — constant fragments; every value binds
            [visibility.ceiling, visibility.ceiling, *args],
        )
        return {(a, b): n for a, b, n in rows}

    @whole
    def kind_alone(self, *, visibility: Visibility, until: str | None = None) -> dict[str, int]:
        """Per kind, how many file entities have no link at all, in or out (an inline item counts for its file).

        Kinds with none are left out. With ``until`` only entities on or before that day are counted, against the links
        there were by then. One grouped read, beside :meth:`kind_links`.
        """
        as_of, args = self._as_of(until, "so", "s", "to_", "t")
        dated = ""
        dated_args: list[object] = []
        if until is not None:
            dated = " AND substr(n.when_lo, 1, 10) <= ?"
            dated_args = [until]
        rows = self._all(
            tuple[str, int],
            f"""
            WITH ends AS (
                SELECT COALESCE(s.derived_from, s.uri) AS a, COALESCE(t.derived_from, t.uri) AS b
                FROM edge e
                JOIN node s ON s.uri = e.source_uri
                JOIN node t ON t.uri = e.target_uri
                LEFT JOIN node so ON so.uri = s.derived_from
                LEFT JOIN node to_ ON to_.uri = t.derived_from
                WHERE s.sensitivity_eff <= ? AND t.sensitivity_eff <= ?{as_of}
            )
            SELECT n.type, count(*) FROM node n
            WHERE n.derived_from IS NULL AND n.sensitivity_eff <= ?{dated}
              AND n.uri NOT IN (SELECT a FROM ends WHERE a <> b UNION SELECT b FROM ends WHERE a <> b)
            GROUP BY n.type
            """,  # noqa: S608 — constant fragments; every value binds
            [visibility.ceiling, visibility.ceiling, *args, visibility.ceiling, *dated_args],
        )
        return dict(rows)

    @staticmethod
    def _as_of(until: str | None, so: str, s: str, to: str, t: str) -> tuple[str, list[object]]:
        """The condition that both ends of a link, each as its file, are dated on or before ``until``."""
        if until is None:
            return "", []
        day = "substr(COALESCE({o}.when_lo, {n}.when_lo), 1, 10) <= ?"
        return f" AND {day.format(o=so, n=s)} AND {day.format(o=to, n=t)}", [until, until]
