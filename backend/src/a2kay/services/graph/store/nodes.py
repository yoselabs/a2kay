from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.uri import node_keys, resolution_key
from a2kay.services.graph.store.base import StoreBase, whole
from a2kay.services.graph.store.model import (
    AUTHORED_SQL,
    NODE_COLUMN_NAMES,
    NODE_COLUMNS,
    NODE_COLUMNS_N,
    UPSERT_SET,
    Node,
    NodeRow,
    Prop,
    row_to_node,
)
from a2kay.services.graph.store.sql import JSON_LIST, as_json, folded

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence
    from datetime import datetime

    from a2kay.core.sensitivity import Visibility


class NodeStore(StoreBase):
    def sync_keys(self, node: Node) -> None:
        keys = frozenset() if node.derived_from else node_keys(node.type, node.id, node.title, node.aliases, node.legal_name)
        old = self._keys_of(node.uri)
        if keys != old:
            self._exec("DELETE FROM node_key WHERE node_uri = ?", [node.uri])
            for key in sorted(keys):
                self._exec("INSERT INTO node_key (node_uri, key, fold) VALUES (?, ?, ?)", [node.uri, key, folded(key)])
            self._changed_nodes.add(node.uri)
            self._changed_keys |= keys | old

    def upsert_node(self, node: Node) -> None:
        self._upserted.add(node.uri)
        self._exec(
            f"""
            INSERT INTO node ({NODE_COLUMNS})
            VALUES ({", ".join("?" * len(NODE_COLUMN_NAMES))})
            ON CONFLICT (uri) DO UPDATE SET {UPSERT_SET},
                sensitivity_eff = max(excluded.sensitivity_own, node.sensitivity_eff)
            """,  # noqa: S608
            [max(node.sensitivity_own, node.sensitivity_eff) if c == "sensitivity_eff" else getattr(node, c) for c in NODE_COLUMN_NAMES],
        )

        self.sync_keys(node)
        self._exec("DELETE FROM node_prop WHERE node_uri = ?", [node.uri])
        typed = (raw if isinstance(raw, Prop) else Prop(raw[0], raw[1]) for raw in node.props)
        rows = {(p.key, p.value): p for p in typed}
        for prop in rows.values():
            self._exec("INSERT INTO node_prop (node_uri, key, value, num, t_lo, t_hi) VALUES (?, ?, ?, ?, ?, ?)", [node.uri, *prop])

    def set_prop(
        self, node_uri: str, key: str, value: str, *, num: float | None = None, t_lo: datetime | None = None, t_hi: datetime | None = None
    ) -> None:
        self._exec("DELETE FROM node_prop WHERE node_uri = ? AND key = ?", [node_uri, key])
        self._exec(
            "INSERT INTO node_prop (node_uri, key, value, num, t_lo, t_hi) VALUES (?, ?, ?, ?, ?, ?)",
            [node_uri, key, value, num, t_lo, t_hi],
        )

    def props_for(self, uri: str) -> dict[str, list[str]]:
        rows = self._all(tuple[str, str], "SELECT key, value FROM node_prop WHERE node_uri = ? ORDER BY key, value", [uri])
        props: dict[str, list[str]] = {}
        for key, value in rows:
            props.setdefault(key, []).append(value)
        return props

    def get_node(self, uri: str) -> Node | None:
        row = self._one(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE uri = ?",  # noqa: S608
            [uri],
        )
        if row is None:
            return None
        return row_to_node(row)

    def _keys_of(self, uri: str) -> frozenset[str]:
        return frozenset(r[0] for r in self._all(tuple[str], "SELECT key FROM node_key WHERE node_uri = ?", [uri]))

    def _unbind(self, *, targets: Collection[str], keys: Collection[str], sources: Collection[str] = ()) -> None:
        if sources:
            moved = self._all(
                tuple[str],
                f"""
                UPDATE edge SET target_uri = NULL
                WHERE source_uri IN {JSON_LIST} AND origin IN {AUTHORED_SQL} AND target_uri IS NOT NULL
                RETURNING source_uri
                """,  # noqa: S608
                [as_json(sorted(sources))],
            )
            self._written.update(r[0] for r in moved)
        if not targets and not keys:
            return
        rows = self._all(
            tuple[str],
            f"""
            UPDATE edge SET target_uri = NULL
            WHERE origin IN {AUTHORED_SQL} AND target_uri IS NOT NULL
              AND (target_uri IN {JSON_LIST} OR key IN {JSON_LIST})
            RETURNING source_uri
            """,  # noqa: S608
            [as_json(targets), as_json(keys)],
        )
        self._written.update(r[0] for r in rows)

    def delete_node(self, uri: str) -> None:
        keys = self._keys_of(uri)
        self._unbind(targets=[uri], keys=keys)
        self._changed_keys |= keys
        self._moved.update(
            r[0] for r in self._all(tuple[str], "SELECT source_uri FROM edge WHERE target_uri = ? AND edge_type = 'contained_in'", [uri])
        )
        self._exec("DELETE FROM edge WHERE target_uri = ?", [uri])
        self._exec("DELETE FROM node WHERE uri = ?", [uri])
        self._exec("DELETE FROM node_key WHERE node_uri = ?", [uri])
        self._exec("DELETE FROM node_prop WHERE node_uri = ?", [uri])

    def delete_derived_from(self, subject_uri: str) -> None:
        self._exec(
            "DELETE FROM edge WHERE source_uri IN (SELECT uri FROM node WHERE derived_from = ?)",
            [subject_uri],
        )
        self._exec("DELETE FROM node_key WHERE node_uri IN (SELECT uri FROM node WHERE derived_from = ?)", [subject_uri])
        self._exec("DELETE FROM node_prop WHERE node_uri IN (SELECT uri FROM node WHERE derived_from = ?)", [subject_uri])
        self._exec("DELETE FROM node WHERE derived_from = ?", [subject_uri])

    def all_nodes(self, *, visibility: Visibility) -> list[Node]:
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE sensitivity_eff <= ?",  # noqa: S608
            [visibility.ceiling],
        )
        return [row_to_node(r) for r in rows]

    def nodes_named(self, text: str, *, visibility: Visibility) -> list[Node]:
        key = resolution_key(text)
        if not key:
            return []
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE sensitivity_eff <= ? AND uri IN (SELECT node_uri FROM node_key WHERE fold = ?)",  # noqa: S608
            [visibility.ceiling, folded(key)],
        )
        nodes = [row_to_node(r) for r in rows]
        lowered = key.lower()
        return sorted(nodes, key=lambda n: (f"{n.type}/{n.id}".lower() != lowered, (n.title or "").lower(), n.uri))

    def recent_nodes(
        self,
        *,
        limit: int,
        visibility: Visibility,
        types: Sequence[str] | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[tuple[Node, str | None, str | None]]:
        kinds = f" AND n.type IN {JSON_LIST}" if types else ""
        days = ""
        day_params: list[object] = []
        if since is not None:
            days += " AND substr(p.value, 1, 10) >= ?"
            day_params.append(since)
        if until is not None:
            days += " AND substr(p.value, 1, 10) <= ?"
            day_params.append(until)
        rows = self._all(
            tuple[*NodeRow, str | None, str | None],
            f"SELECT {NODE_COLUMNS_N}, c.value, p.value FROM node n "  # noqa: S608
            "LEFT JOIN node_prop p ON p.node_uri = n.uri AND p.key = 'updated' "
            "LEFT JOIN node_prop c ON c.node_uri = n.uri AND c.key = 'created' "
            f"WHERE n.derived_from IS NULL AND n.sensitivity_eff <= ?{kinds}{days} ORDER BY p.value DESC NULLS LAST, n.uri LIMIT ?",
            [visibility.ceiling, *([as_json(list(types))] if types else []), *day_params, limit],
        )
        return [(row_to_node(r[:-2]), r[-2], r[-1]) for r in rows]

    def nodes_at_paths(self, rels: Sequence[str]) -> list[Node]:
        if not rels:
            return []
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE path IN {JSON_LIST}",  # noqa: S608
            [as_json(rels)],
        )
        return [row_to_node(r) for r in rows]

    def file_stamps(self, rels: Sequence[str] | None = None) -> dict[str, tuple[int, int]]:
        if rels is None:
            rows = self._all(tuple[str, int, int], "SELECT path, size, mtime_ns FROM file_stamp")
        else:
            sql = f"SELECT path, size, mtime_ns FROM file_stamp WHERE path IN {JSON_LIST}"  # noqa: S608
            rows = self._all(tuple[str, int, int], sql, [as_json(rels)])
        return {path: (size, mtime_ns) for path, size, mtime_ns in rows}

    def set_file_stamps(self, stamps: Mapping[str, tuple[int, int]]) -> None:
        if stamps:
            with self._lock:
                self._conn.executemany(
                    "INSERT INTO file_stamp (path, size, mtime_ns) VALUES (?, ?, ?) "
                    "ON CONFLICT (path) DO UPDATE SET size = excluded.size, mtime_ns = excluded.mtime_ns",
                    [(path, size, mtime_ns) for path, (size, mtime_ns) in stamps.items()],
                )

    def delete_file_stamps(self, rels: Sequence[str]) -> None:
        if rels:
            self._exec(f"DELETE FROM file_stamp WHERE path IN {JSON_LIST}", [as_json(rels)])  # noqa: S608

    def keep_file_stamps(self, rels: Collection[str]) -> None:
        self._exec(f"DELETE FROM file_stamp WHERE path NOT IN {JSON_LIST}", [as_json(rels)])  # noqa: S608

    def nodes_at_uris(self, uris: Sequence[str], *, visibility: Visibility) -> list[Node]:
        if not uris:
            return []
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE uri IN {JSON_LIST} AND sensitivity_eff <= ?",  # noqa: S608
            [as_json(uris), visibility.ceiling],
        )
        return [row_to_node(r) for r in rows]

    def nodes_under(self, rel_dir: str) -> list[Node]:
        prefix = rel_dir.rstrip("/") + "/"
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE substr(path, 1, ?) = ?",  # noqa: S608
            [len(prefix), prefix],
        )
        return [row_to_node(r) for r in rows]

    def max_numeric_id(self, type_: str) -> int:
        row = self._one(
            tuple[int | None],
            "SELECT MAX(CAST(id AS INTEGER)) FROM node WHERE type = ? AND id GLOB '[0-9]*' AND id NOT GLOB '*[^0-9]*'",
            [type_],
        )
        return row[0] if row and row[0] is not None else 0

    def max_handle(self, parent_uri: str) -> int:
        row = self._one(
            tuple[float | None],
            """
            SELECT MAX(p.num) FROM node_prop p JOIN edge e ON e.source_uri = p.node_uri
            WHERE p.key = 'handle' AND e.edge_type = 'contained_in' AND e.target_uri = ?
            """,
            [parent_uri],
        )
        return int(row[0]) if row and row[0] is not None else 0

    def pending(self) -> list[str]:
        rows = self._all(
            tuple[str],
            "SELECT uri FROM node WHERE projection_pending = 1 ORDER BY uri",
        )
        return [r[0] for r in rows]

    @whole
    def field_values(self, uris: Sequence[str], props: Sequence[str], links: Sequence[str]) -> dict[str, dict[str, list[str]]]:
        out: dict[str, dict[str, list[str]]] = {}
        if not uris:
            return out
        if props:
            for uri, key, value in self._all(
                tuple[str, str, str],
                f"SELECT node_uri, key, value FROM node_prop WHERE node_uri IN {JSON_LIST} AND key IN {JSON_LIST} "  # noqa: S608
                "ORDER BY node_uri, key, value",
                [as_json(uris), as_json(props)],
            ):
                out.setdefault(uri, {}).setdefault(key, []).append(value)
        if links:
            for uri, key, value in self._all(
                tuple[str, str, str],
                "SELECT source_uri, edge_type, coalesce(target_uri, text) FROM edge "  # noqa: S608
                f"WHERE source_uri IN {JSON_LIST} AND edge_type IN {JSON_LIST} ORDER BY source_uri, edge_type, key",
                [as_json(uris), as_json(links)],
            ):
                out.setdefault(uri, {}).setdefault(key, []).append(value)
        return out

    @whole
    def child_counts(self, uris: Sequence[str], *, visibility: Visibility) -> dict[str, int]:
        if not uris:
            return {}
        rows = self._all(
            tuple[str, int],
            "SELECT e.target_uri, count(DISTINCT e.source_uri) FROM edge e JOIN node c ON c.uri = e.source_uri "  # noqa: S608
            f"WHERE e.edge_type = 'contained_in' AND e.target_uri IN {JSON_LIST} AND c.sensitivity_eff <= ? GROUP BY e.target_uri",
            [as_json(uris), visibility.ceiling],
        )
        return dict(rows)

    @whole
    def nodes_prefixed(self, text: str, *, visibility: Visibility, limit: int | None = 20) -> list[Node]:
        key = folded(text.strip())
        if not key:
            return []
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE derived_from IS NULL AND sensitivity_eff <= ? AND uri IN "  # noqa: S608
            "(SELECT node_uri FROM node_key WHERE substr(fold, 1, ?) = ? AND fold <> ? AND substr(fold, ?, 1) NOT IN (':', '/')) "
            "ORDER BY py_lower(coalesce(title, id)), uri LIMIT ?",
            [visibility.ceiling, len(key), key, key, len(key) + 1, -1 if limit is None else limit],
        )
        return [row_to_node(r) for r in rows]

    @whole
    def aliases_matching(self, uris: Sequence[str], text: str) -> dict[str, str]:
        key = folded(resolution_key(text))
        if not uris or not key:
            return {}
        marks = ",".join("?" * len(uris))
        rows = self._all(
            tuple[str, str, str, str, str, str | None],
            f"SELECT k.node_uri, k.key, k.fold, n.type, n.id, n.title FROM node_key k JOIN node n ON n.uri = k.node_uri "  # noqa: S608
            f"WHERE k.node_uri IN ({marks}) AND substr(k.fold, 1, ?) = ? ORDER BY k.fold <> ?, k.key",
            [*uris, len(key), key, key],
        )
        out: dict[str, str] = {}
        by_own: set[str] = set()
        for uri, alias, fold, type_, id_, title in rows:
            if fold in {folded(resolution_key(x)) for x in (f"{type_}/{id_}", id_, title) if x}:
                by_own.add(uri)
            elif uri not in out:
                out[uri] = alias
        return {uri: alias for uri, alias in out.items() if uri not in by_own}

    def created_with(self, type_: str, fingerprint: str) -> list[str]:
        rows = self._all(tuple[str], "SELECT uri FROM node WHERE type = ? AND create_fp = ? ORDER BY uri", [type_, fingerprint])
        return [r[0] for r in rows]

    def same_body(self, type_: str, digest: str) -> list[str]:
        return [
            r[0] for r in self._all(tuple[str], "SELECT uri FROM node WHERE type = ? AND body_digest = ? ORDER BY uri", [type_, digest])
        ]
