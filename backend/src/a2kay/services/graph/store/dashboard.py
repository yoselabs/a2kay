from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.graph.store.base import StoreBase, whole
from a2kay.services.graph.store.model import CONTAINED_IN, Activity, Overview, OverviewNode
from a2kay.services.graph.store.sql import JSON_LIST, as_json

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.core.sensitivity import Visibility


class DashboardStore(StoreBase):
    @whole
    def activity(self, *, since: str, today: str, visibility: Visibility) -> Activity:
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
        links = f"""
            WITH link AS (
                SELECT DISTINCT COALESCE(s.derived_from, s.uri) AS a, COALESCE(t.derived_from, t.uri) AS b, e.edge_type AS kind
                FROM edge e
                JOIN node s ON s.uri = e.source_uri
                JOIN node t ON t.uri = e.target_uri
                WHERE e.edge_type <> '{CONTAINED_IN}' AND s.sensitivity_eff <= ? AND t.sensitivity_eff <= ?
            )
        """  # noqa: S608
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
            """,  # noqa: S608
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
            """,  # noqa: S608
            [visibility.ceiling, visibility.ceiling, *args],
        )
        return {(a, b): n for a, b, n in rows}

    @whole
    def kind_alone(self, *, visibility: Visibility, until: str | None = None) -> dict[str, int]:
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
            """,  # noqa: S608
            [visibility.ceiling, visibility.ceiling, *args, visibility.ceiling, *dated_args],
        )
        return dict(rows)

    @staticmethod
    def _as_of(until: str | None, so: str, s: str, to: str, t: str) -> tuple[str, list[object]]:
        if until is None:
            return "", []
        day = "substr(COALESCE({o}.when_lo, {n}.when_lo), 1, 10) <= ?"
        return f" AND {day.format(o=so, n=s)} AND {day.format(o=to, n=t)}", [until, until]
