from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.uri import canonical_id, resolution_key
from a2kay.core.vault import scope as lexical
from a2kay.services.graph.store.base import whole
from a2kay.services.graph.store.edges import EdgeStore
from a2kay.services.graph.store.model import (
    AUTHORED_SQL,
    CONTAINED_IN,
    Edge,
    anchor_of,
    uri_of,
)
from a2kay.services.graph.store.sql import JSON_LIST, MAX_CONTAINMENT_DEPTH, as_json

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence


class BindingStore(EdgeStore):
    @whole
    def resolve(
        self,
        link_text: str,
        source_type: str,
        *,
        kinds: Collection[str] | None = None,
        scope: str | None = None,
    ) -> tuple[str | None, list[tuple[str, float]]]:
        del source_type
        key = resolution_key(link_text)
        bound, several = self._choose(key, self._candidates(key, kinds), scope, {})
        if bound is None and not several:
            along = [u for u in self.along_path(key) if not kinds or u.split("/")[-2] in kinds]
            return (along[0], []) if len(along) == 1 else (None, [(u, 1.0) for u in along])
        return bound, several

    @whole
    def along_path(self, text: str) -> list[str]:
        parts = text.strip().split("/")
        if len(parts) < 3 or not all(parts):
            return []
        head = resolution_key(f"{parts[0]}/{parts[1]}")
        rows = self._all(tuple[str], "SELECT uri FROM node WHERE id = ? AND derived_from IS NULL ORDER BY uri", [canonical_id(parts[-1])])
        parents: dict[str, str] = {}
        found: list[str] = []
        for (uri,) in rows:
            ref = anchor_of(uri)
            seen = {ref}
            while ref:
                self._learn_parents([ref], parents)
                ref = parents.get(ref, "")
                if ref in seen:
                    break
                seen.add(ref)
                if ref == head:
                    found.append(uri)
                    break
        return found

    def _candidates(self, key: str, kinds: Collection[str] | None) -> list[str]:
        sql = "SELECT DISTINCT k.node_uri FROM node_key k"
        params: list[str] = []
        if kinds:
            sql += f" JOIN node n ON n.uri = k.node_uri AND n.type IN ({', '.join('?' for _ in kinds)})"
            params.extend(kinds)
        sql += " WHERE k.key = ? ORDER BY k.node_uri"
        return [r[0] for r in self._all(tuple[str], sql, [*params, key])]

    def _choose(
        self, key: str, uris: Sequence[str], scope: str | None, parents: dict[str, str]
    ) -> tuple[str | None, list[tuple[str, float]]]:
        exact = [u for u in uris if anchor_of(u) == key]
        if exact:
            return exact[0], []
        if len(uris) == 1 and scope is None:
            return uris[0], []
        refs = [anchor_of(u) for u in uris]
        self._learn_parents(refs, parents)
        bound, several = lexical.choose(
            {ref: parents.get(ref, "") for ref in refs}, levels=None if scope is None else self._levels(scope, parents)
        )
        return (uri_of(bound) if bound is not None else None), [(uri_of(r), 1.0) for r in several]

    @whole
    def pick(self, uris: Sequence[str], scope: str | None) -> tuple[str | None, list[str]]:
        refs = [anchor_of(u) for u in uris]
        parents: dict[str, str] = {}
        self._learn_parents(refs, parents)
        bound, several = lexical.choose(
            {ref: parents.get(ref, "") for ref in refs}, levels=None if scope is None else self._levels(scope, parents)
        )
        return (uri_of(bound) if bound is not None else None), [uri_of(r) for r in several]

    def _learn_parents(self, refs: Sequence[str], parents: dict[str, str]) -> None:
        unknown = [r for r in refs if r not in parents]
        if not unknown:
            return
        rows = self._all(
            tuple[str, str | None],
            f"SELECT source_uri, target_uri FROM edge WHERE edge_type = 'contained_in' AND source_uri IN {JSON_LIST}",  # noqa: S608
            [as_json(uri_of(r) for r in unknown)],
        )
        parents.update(dict.fromkeys(unknown, ""))
        parents.update({anchor_of(s): anchor_of(t) for s, t in rows if t is not None})

    def _levels(self, scope: str, parents: dict[str, str]) -> list[str]:
        levels: list[str] = []
        ref = scope
        while ref and ref not in levels:
            levels.append(ref)
            self._learn_parents([ref], parents)
            ref = parents.get(ref, "")
        return [*levels, ""]

    def _container_at_path(self, rel_path_prefix: str, container_types: Collection[str]) -> str | None:
        if not container_types:
            return None
        placeholders = ", ".join("?" for _ in container_types)
        rows = self._all(
            tuple[str],
            f"""
            SELECT uri FROM node
            WHERE substr(path, 1, ?) = ?
              AND instr(substr(path, ?), '/') = 0
              AND type IN ({placeholders})
            ORDER BY path LIMIT 1
            """,  # noqa: S608
            [len(rel_path_prefix) + 1, f"{rel_path_prefix}/", len(rel_path_prefix) + 2, *container_types],
        )
        return rows[0][0] if rows else None

    def bind_all_pending(self, scopes: Mapping[tuple[str, str], Collection[str]] | None = None, *, everything: bool = False) -> int:
        under = tuple(sorted((pair, tuple(sorted(kinds))) for pair, kinds in (scopes or {}).items()))
        whole = everything or under != self._bound_under
        below = self._below(self._moved)
        self._unbind(targets=sorted(self._changed_nodes), keys=sorted(self._changed_keys | self._keys_of_many(below)), sources=below)
        waiting = f"""
            SELECT DISTINCT e.source_uri, n.type, e.edge_type, e.key
            FROM {{rows}} JOIN node n ON n.uri = e.source_uri
            WHERE e.target_uri IS NULL AND e.origin IN {AUTHORED_SQL}
            """  # noqa: S608
        if whole:
            groups = self._all(tuple[str, str, str, str], waiting.format(rows="edge e"))
        else:
            keys = self._changed_keys | self._keys_of_many(below)
            groups = self._all(
                tuple[str, str, str, str],
                waiting.format(rows="json_each(?) j CROSS JOIN edge e ON e.source_uri = j.value")
                + " UNION "
                + waiting.format(rows="json_each(?) j CROSS JOIN edge e ON e.key = j.value"),
                [as_json(sorted(self._written | below)), as_json(sorted(keys))],
            )
        bindings: list[tuple[str, str, str, str]] = []
        found: dict[tuple[str, tuple[str, ...]], list[str]] = {}
        parents: dict[str, str] = {}
        for source_uri, source_type, edge_type, key in groups:
            accepted = (scopes or {}).get((source_type, edge_type))
            candidates = found.setdefault((key, tuple(sorted(accepted or ()))), self._candidates(key, accepted))
            uri, _several = self._choose(key, candidates, anchor_of(source_uri), parents)
            if uri:
                bindings.append((source_uri, edge_type, key, uri))
        bound = self._bind(bindings)
        self._changed_nodes.clear()
        self._changed_keys.clear()
        self._written.clear()
        self._bound_under = under
        return bound

    def _keys_of_many(self, uris: Collection[str]) -> set[str]:
        if not uris:
            return set()
        sql = f"SELECT key FROM node_key WHERE node_uri IN {JSON_LIST}"  # noqa: S608
        return {r[0] for r in self._all(tuple[str], sql, [as_json(uris)])}

    def _below(self, uris: Collection[str]) -> set[str]:
        if not uris:
            return set()
        rows = self._all(
            tuple[str],
            f"""
            WITH RECURSIVE below(uri, depth) AS (
                SELECT value, 0 FROM json_each(?)
                UNION
                SELECT e.source_uri, b.depth + 1 FROM edge e JOIN below b ON e.target_uri = b.uri
                WHERE e.edge_type = 'contained_in' AND b.depth < {MAX_CONTAINMENT_DEPTH}
            )
            SELECT DISTINCT uri FROM below
            """,  # noqa: S608
            [as_json(sorted(uris))],
        )
        return {r[0] for r in rows}

    def nodes_missing_containment(
        self, nestable_types: Collection[str], container_types: Collection[str] = (), *, everything: bool = False
    ) -> list[tuple[str, str, str]]:
        if not nestable_types:
            return []
        placeholders = ", ".join("?" for _ in nestable_types)
        missing = f"""
            SELECT n.uri, n.type, n.path FROM {{rows}}
            WHERE n.path IS NOT NULL AND n.derived_from IS NULL
              AND +n.type IN ({placeholders}) AND {{within}}
              AND NOT EXISTS (SELECT 1 FROM edge e WHERE e.source_uri = n.uri AND e.edge_type = 'contained_in')
            """  # noqa: S608
        under = (tuple(sorted(nestable_types)), tuple(sorted(container_types)))
        whole = everything or under != self._contained_under
        self._asked_under = under
        if whole:
            rows = self._all(tuple[str, str, str], missing.format(rows="node n", within="1"), list(nestable_types))
            return [(r[0], r[1], r[2]) for r in rows]
        found: dict[str, tuple[str, str, str]] = {}
        for r in self._all(
            tuple[str, str, str],
            missing.format(rows="json_each(?) j CROSS JOIN node n ON n.uri = j.value", within="1"),
            [as_json(sorted(self._upserted | self._moved)), *nestable_types],
        ):
            found[r[0]] = (r[0], r[1], r[2])
        paths: list[tuple[str]] = (
            self._all(
                tuple[str],
                f"SELECT path FROM node WHERE uri IN {JSON_LIST} AND path IS NOT NULL AND type IN ({', '.join('?' for _ in container_types)})",  # noqa: S608, E501
                [as_json(sorted(self._upserted)), *container_types],
            )
            if container_types
            else []
        )
        for row in paths:
            folder = row[0].rpartition("/")[0]
            low, high = (f"{folder}/", f"{folder}0") if folder else ("", "\U0010ffff")
            for r in self._all(
                tuple[str, str, str], missing.format(rows="node n", within="n.path >= ? AND n.path < ?"), [*nestable_types, low, high]
            ):
                found[r[0]] = (r[0], r[1], r[2])
        return list(found.values())

    def bind_containment(self, pairs: Iterable[tuple[str, str]], container_types: Collection[str]) -> int:
        bound = 0
        cache: dict[str, str | None] = {}
        for child_uri, parent_path in pairs:
            if parent_path not in cache:
                cache[parent_path] = self._container_at_path(parent_path, container_types)
            parent_uri = cache[parent_path]
            if parent_uri is not None and parent_uri != child_uri:
                self.upsert_edge(
                    Edge(
                        source_uri=child_uri,
                        edge_type=CONTAINED_IN,
                        key=parent_path,
                        text=parent_path,
                        origin="contained_in",
                        target_uri=parent_uri,
                    ),
                )
                bound += 1
        return bound

    def _bind(self, bindings: Sequence[tuple[str, str, str, str]]) -> int:
        if not bindings:
            return 0
        with self._lock:
            cursor = self._conn.executemany(
                f"""
                UPDATE edge SET target_uri = ?
                WHERE source_uri = ? AND edge_type = ? AND key = ? AND target_uri IS NULL AND origin IN {AUTHORED_SQL}
                """,  # noqa: S608
                [(uri, source, edge_type, key) for source, edge_type, key, uri in bindings],
            )
            return cursor.rowcount
