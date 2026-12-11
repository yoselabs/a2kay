"""The node rows of the graph store: written, found by uri, path, name or kind, and counted."""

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
    """Nodes: what a node answers to, its properties, and the lookups that return nodes."""

    def sync_keys(self, node: Node) -> None:
        """Rewrite what ``node`` answers to when the rule that derives it gave a different set.

        Called by :meth:`upsert_node`, and by the indexer for a file whose content did not change:
        the keys come from code (:func:`a2kay.core.uri.node_keys`), so a file the walk skips as
        unchanged would otherwise keep the keys an older build gave it.
        """
        keys = frozenset() if node.derived_from else node_keys(node.type, node.id, node.title, node.aliases, node.legal_name)
        old = self._keys_of(node.uri)
        if keys != old:
            self._exec("DELETE FROM node_key WHERE node_uri = ?", [node.uri])
            for key in sorted(keys):
                self._exec("INSERT INTO node_key (node_uri, key, fold) VALUES (?, ?, ?)", [node.uri, key, folded(key)])
            # A reference naming any key this node gained or lost may now bind
            # differently — to it, to nothing (a namesake makes it ambiguous), or to
            # something else. Unbound by the next bind step, which binds it again.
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
            """,  # noqa: S608 — every interpolated name is from NODE_COLUMN_NAMES; values bind
            [max(node.sensitivity_own, node.sensitivity_eff) if c == "sensitivity_eff" else getattr(node, c) for c in NODE_COLUMN_NAMES],
        )

        # What this node answers to (edge-lifecycle). Rewritten only when it changed: the
        # keys are an ART index, and the unchanged case is every re-index of a file whose
        # body moved and whose names did not. A derived node answers to nothing — an
        # inline item is never a link target.
        self.sync_keys(node)
        # Rebuild this node's generic properties (generic-node-properties), same replace-all
        # lifecycle as node_key so filtering stays in lockstep with the frontmatter.
        self._exec("DELETE FROM node_prop WHERE node_uri = ?", [node.uri])
        typed = (raw if isinstance(raw, Prop) else Prop(raw[0], raw[1]) for raw in node.props)
        rows = {(p.key, p.value): p for p in typed}  # dedupe exact (key, value) pairs
        for prop in rows.values():
            self._exec("INSERT INTO node_prop (node_uri, key, value, num, t_lo, t_hi) VALUES (?, ?, ?, ?, ?, ?)", [node.uri, *prop])

    def set_prop(
        self, node_uri: str, key: str, value: str, *, num: float | None = None, t_lo: datetime | None = None, t_hi: datetime | None = None
    ) -> None:
        """Set a single generic property (generic-node-properties D5).

        Replaces the node's rows for ``key`` with one ``(key, value)`` — the write path
        for a value the entity did not author (a field's declared ``default``, ADR 0038),
        callable after the initial upsert.
        """
        self._exec("DELETE FROM node_prop WHERE node_uri = ? AND key = ?", [node_uri, key])
        self._exec(
            "INSERT INTO node_prop (node_uri, key, value, num, t_lo, t_hi) VALUES (?, ?, ?, ?, ?, ?)",
            [node_uri, key, value, num, t_lo, t_hi],
        )

    def props_for(self, uri: str) -> dict[str, list[str]]:
        """The properties indexed for ``uri``, each key with every value it holds.

        A list, not one value: a list field is stored as one row per element, and a flat
        ``{key: value}`` would keep whichever row came last. Keys and values are sorted.
        """
        rows = self._all(tuple[str, str], "SELECT key, value FROM node_prop WHERE node_uri = ? ORDER BY key, value", [uri])
        props: dict[str, list[str]] = {}
        for key, value in rows:
            props.setdefault(key, []).append(value)
        return props

    def get_node(self, uri: str) -> Node | None:
        row = self._one(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE uri = ?",  # noqa: S608 — a fixed column list, no caller input
            [uri],
        )
        if row is None:
            return None
        return row_to_node(row)

    def _keys_of(self, uri: str) -> frozenset[str]:
        return frozenset(r[0] for r in self._all(tuple[str], "SELECT key FROM node_key WHERE node_uri = ?", [uri]))

    def _unbind(self, *, targets: Collection[str], keys: Collection[str], sources: Collection[str] = ()) -> None:
        """Clear the target of every written reference bound to one of ``targets``, naming
        one of ``keys`` or written by one of ``sources``. They wait again, and
        :meth:`bind_all_pending` decides."""
        if sources:
            # A statement of its own: with the OR below the planner stops using the source index.
            moved = self._all(
                tuple[str],
                f"""
                UPDATE edge SET target_uri = NULL
                WHERE source_uri IN {JSON_LIST} AND origin IN {AUTHORED_SQL} AND target_uri IS NOT NULL
                RETURNING source_uri
                """,  # noqa: S608 — constants only; every value binds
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
            """,  # noqa: S608 — constants only; every value binds
            [as_json(targets), as_json(keys)],
        )
        self._written.update(r[0] for r in rows)  # each waits again: the next bind tries it

    def delete_node(self, uri: str) -> None:
        """Delete a node, and leave nothing pointing at it (edge-lifecycle).

        A written reference to it waits again (and may bind to a namesake that is now
        the only match); a structural edge to it — a child's ``contained_in``, which a
        new parent re-derives from the path — is dropped.
        """
        keys = self._keys_of(uri)
        self._unbind(targets=[uri], keys=keys)
        self._changed_keys |= keys  # a reference it made ambiguous may bind now
        # What it contained loses its container: their scope and level are settled again.
        self._moved.update(
            r[0] for r in self._all(tuple[str], "SELECT source_uri FROM edge WHERE target_uri = ? AND edge_type = 'contained_in'", [uri])
        )
        self._exec("DELETE FROM edge WHERE target_uri = ?", [uri])
        self._exec("DELETE FROM node WHERE uri = ?", [uri])
        self._exec("DELETE FROM node_key WHERE node_uri = ?", [uri])
        self._exec("DELETE FROM node_prop WHERE node_uri = ?", [uri])

    def delete_derived_from(self, subject_uri: str) -> None:
        """Drop every node derived from ``subject_uri`` and those nodes' outgoing edges.

        Owner-scoped cleanup (reify-statements D3, ADR 0038): a subject's inline-item
        nodes are re-projected from its frontmatter each index, so before re-deriving we
        sweep the prior projection — the derived nodes AND the edges that originate at
        them (an item's own link fields), which the subject-scoped
        ``delete_edges_from`` cannot reach. This keeps an edited or removed item from
        leaving an orphan node or edge on a live index (the full-rebuild path is
        already clean).
        """
        self._exec(
            "DELETE FROM edge WHERE source_uri IN (SELECT uri FROM node WHERE derived_from = ?)",
            [subject_uri],
        )
        self._exec("DELETE FROM node_key WHERE node_uri IN (SELECT uri FROM node WHERE derived_from = ?)", [subject_uri])
        self._exec("DELETE FROM node_prop WHERE node_uri IN (SELECT uri FROM node WHERE derived_from = ?)", [subject_uri])
        self._exec("DELETE FROM node WHERE derived_from = ?", [subject_uri])

    def all_nodes(self, *, visibility: Visibility) -> list[Node]:
        """Every node ``visibility`` admits."""
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE sensitivity_eff <= ?",  # noqa: S608 — a fixed column list, no caller input
            [visibility.ceiling],
        )
        return [row_to_node(r) for r in rows]

    def nodes_named(self, text: str, *, visibility: Visibility) -> list[Node]:
        """The nodes that answer to ``text`` as a name, ignoring case: ref, id, title, alias.

        The search name tier. Link resolution stays literal (``resolve``); this is a read
        an agent types, and ``r189`` should find ``R189``. A node whose ``type/id`` is the
        text comes first, then by title.
        """
        key = resolution_key(text)
        if not key:
            return []
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE sensitivity_eff <= ? AND uri IN (SELECT node_uri FROM node_key WHERE fold = ?)",  # noqa: S608 — a fixed column list, the text binds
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
        """File-backed nodes, newest ``updated`` first, each with its ``created`` and ``updated`` stamps.

        ``updated`` is the server's write stamp as the indexer recorded it, so the order
        survives a checkout that resets every file's mtime. A node without one sorts
        last; ties fall to the uri, so the answer is total. Derived inline nodes have no
        file and no stamp of their own, and are left out. ``types`` keeps only those kinds. ``since`` and
        ``until`` (days, ``2026-01-31``, both inclusive) keep what was last written in between, by the
        day of its ``updated`` stamp; a node without a stamp is then left out.
        """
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
            f"SELECT {NODE_COLUMNS_N}, c.value, p.value FROM node n "  # noqa: S608 — a fixed column list, no caller input
            "LEFT JOIN node_prop p ON p.node_uri = n.uri AND p.key = 'updated' "
            "LEFT JOIN node_prop c ON c.node_uri = n.uri AND c.key = 'created' "
            f"WHERE n.derived_from IS NULL AND n.sensitivity_eff <= ?{kinds}{days} ORDER BY p.value DESC NULLS LAST, n.uri LIMIT ?",
            [visibility.ceiling, *([as_json(list(types))] if types else []), *day_params, limit],
        )
        return [(row_to_node(r[:-2]), r[-2], r[-1]) for r in rows]

    def nodes_at_paths(self, rels: Sequence[str]) -> list[Node]:
        """The nodes whose ``path`` is one of ``rels`` (vault-relative), in no order.

        A lookup rather than a scan: pruning a deleted file used to mean walking
        :meth:`all_nodes` and filtering in Python, which every delete on the write
        path would pay in full.
        """
        if not rels:
            return []
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE path IN {JSON_LIST}",  # noqa: S608 — a fixed column list; the paths bind
            [as_json(rels)],
        )
        return [row_to_node(r) for r in rows]

    # --- file stamps (unblock-the-loop) -------------------------------------

    def file_stamps(self, rels: Sequence[str] | None = None) -> dict[str, tuple[int, int]]:
        """``path → (size, mtime_ns)`` as each file was last read, for ``rels`` or every file."""
        if rels is None:
            rows = self._all(tuple[str, int, int], "SELECT path, size, mtime_ns FROM file_stamp")
        else:
            sql = f"SELECT path, size, mtime_ns FROM file_stamp WHERE path IN {JSON_LIST}"  # noqa: S608 — a constant; the paths bind
            rows = self._all(tuple[str, int, int], sql, [as_json(rels)])
        return {path: (size, mtime_ns) for path, size, mtime_ns in rows}

    def set_file_stamps(self, stamps: Mapping[str, tuple[int, int]]) -> None:
        """Record each file's stamp, replacing what was there."""
        if stamps:
            with self._lock:
                self._conn.executemany(
                    "INSERT INTO file_stamp (path, size, mtime_ns) VALUES (?, ?, ?) "
                    "ON CONFLICT (path) DO UPDATE SET size = excluded.size, mtime_ns = excluded.mtime_ns",
                    [(path, size, mtime_ns) for path, (size, mtime_ns) in stamps.items()],
                )

    def delete_file_stamps(self, rels: Sequence[str]) -> None:
        if rels:
            self._exec(f"DELETE FROM file_stamp WHERE path IN {JSON_LIST}", [as_json(rels)])  # noqa: S608 — a constant; the paths bind

    def keep_file_stamps(self, rels: Collection[str]) -> None:
        """Drop every stamp but those of ``rels``: a whole-vault walk met only these files."""
        self._exec(f"DELETE FROM file_stamp WHERE path NOT IN {JSON_LIST}", [as_json(rels)])  # noqa: S608 — a constant; the paths bind

    def nodes_at_uris(self, uris: Sequence[str], *, visibility: Visibility) -> list[Node]:
        """The nodes at ``uris`` that ``visibility`` admits, in no order; a uri with no node is left out."""
        if not uris:
            return []
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE uri IN {JSON_LIST} AND sensitivity_eff <= ?",  # noqa: S608 — a fixed column list; the uris bind
            [as_json(uris), visibility.ceiling],
        )
        return [row_to_node(r) for r in rows]

    def nodes_under(self, rel_dir: str) -> list[Node]:
        """The nodes whose ``path`` lies under the vault-relative folder ``rel_dir``."""
        prefix = rel_dir.rstrip("/") + "/"
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE substr(path, 1, ?) = ?",  # noqa: S608 — a fixed column list, value bound
            [len(prefix), prefix],
        )
        return [row_to_node(r) for r in rows]

    def max_numeric_id(self, type_: str) -> int:
        """The largest numeric ``id`` among this type's nodes, or ``0`` when there is none.

        What id-minting asks. The vault walk it replaces read and frontmatter-parsed every
        ``.md`` in the vault on every create, to compute one number the index already holds.

        Non-numeric ids (``morgan``, ``P095``) are not candidates: only an all-digit id is
        cast (a bare ``CAST`` would read ``P095`` as 0 and ``3a`` as 3). Ids are canonical
        here (ADR 0032), so a padded ``085`` is stored as ``85`` and no padding survives to
        confuse the maximum.
        """
        row = self._one(
            tuple[int | None],
            "SELECT MAX(CAST(id AS INTEGER)) FROM node WHERE type = ? AND id GLOB '[0-9]*' AND id NOT GLOB '*[^0-9]*'",
            [type_],
        )
        return row[0] if row and row[0] is not None else 0

    def max_handle(self, parent_uri: str) -> int:
        """The largest ``handle`` among the entities directly under ``parent_uri``, or ``0``.

        What handle-minting asks (ADR 0050): a handle counts siblings under one parent, so
        decisions number from 1 in every project.
        """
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
        """The uris of every entity holding an attachment whose projection is pending (ADR 0054).

        The projection queue: the job's scheduled backstop enumerates it. Ordered by uri for a
        stable sweep; re-derived from the index each call.
        """
        rows = self._all(
            tuple[str],
            "SELECT uri FROM node WHERE projection_pending = 1 ORDER BY uri",
        )
        return [r[0] for r in rows]

    @whole
    def field_values(self, uris: Sequence[str], props: Sequence[str], links: Sequence[str]) -> dict[str, dict[str, list[str]]]:
        """Each node's values of ``props`` (its ``node_prop`` text) and of ``links`` (the
        target uri, or the text while the link waits) — what a row summary is built from,
        with no file opened."""
        out: dict[str, dict[str, list[str]]] = {}
        if not uris:
            return out
        if props:
            for uri, key, value in self._all(
                tuple[str, str, str],
                f"SELECT node_uri, key, value FROM node_prop WHERE node_uri IN {JSON_LIST} AND key IN {JSON_LIST} "  # noqa: S608 — constants only; values bind
                "ORDER BY node_uri, key, value",
                [as_json(uris), as_json(props)],
            ):
                out.setdefault(uri, {}).setdefault(key, []).append(value)
        if links:
            for uri, key, value in self._all(
                tuple[str, str, str],
                "SELECT source_uri, edge_type, coalesce(target_uri, text) FROM edge "  # noqa: S608 — constants only; values bind
                f"WHERE source_uri IN {JSON_LIST} AND edge_type IN {JSON_LIST} ORDER BY source_uri, edge_type, key",
                [as_json(uris), as_json(links)],
            ):
                out.setdefault(uri, {}).setdefault(key, []).append(value)
        return out

    @whole
    def child_counts(self, uris: Sequence[str], *, visibility: Visibility) -> dict[str, int]:
        """How many entities ``visibility`` admits each of ``uris`` directly contains — one
        query for a whole response."""
        if not uris:
            return {}
        rows = self._all(
            tuple[str, int],
            "SELECT e.target_uri, count(DISTINCT e.source_uri) FROM edge e JOIN node c ON c.uri = e.source_uri "  # noqa: S608 — constants only; values bind
            f"WHERE e.edge_type = 'contained_in' AND e.target_uri IN {JSON_LIST} AND c.sensitivity_eff <= ? GROUP BY e.target_uri",
            [as_json(uris), visibility.ceiling],
        )
        return dict(rows)

    @whole
    def nodes_prefixed(self, text: str, *, visibility: Visibility, limit: int | None = 20) -> list[Node]:
        """Nodes whose title or an alias starts with ``text``, ignoring case, and is not
        ``text`` itself — the name tier's prefix half, served from ``node_key``. ``None``
        is every one: a tier that is counted is never cut before its filters run.

        A key that goes on from ``text`` with ``:`` or ``/`` is a code under it
        (``P160:S102`` under ``P160``), not a name for it (a2kay-p0h0.16)."""
        key = folded(text.strip())
        if not key:
            return []
        rows = self._all(
            NodeRow,
            f"SELECT {NODE_COLUMNS} FROM node WHERE derived_from IS NULL AND sensitivity_eff <= ? AND uri IN "  # noqa: S608 — a fixed column list, the text binds
            "(SELECT node_uri FROM node_key WHERE substr(fold, 1, ?) = ? AND fold <> ? AND substr(fold, ?, 1) NOT IN (':', '/')) "
            "ORDER BY py_lower(coalesce(title, id)), uri LIMIT ?",
            [visibility.ceiling, len(key), key, key, len(key) + 1, -1 if limit is None else limit],
        )
        return [row_to_node(r) for r in rows]

    @whole
    def aliases_matching(self, uris: Sequence[str], text: str) -> dict[str, str]:
        """Per node, the alias that ``text`` names exactly, else one it is a prefix of.

        A key that is the node's ref, id or title is not an alias: a row the title found
        names none. Alias spelling as the file wrote it (``P168``), first by spelling.
        """
        key = folded(resolution_key(text))
        if not uris or not key:
            return {}
        marks = ",".join("?" * len(uris))
        rows = self._all(
            tuple[str, str, str, str, str, str | None],
            f"SELECT k.node_uri, k.key, k.fold, n.type, n.id, n.title FROM node_key k JOIN node n ON n.uri = k.node_uri "  # noqa: S608 — placeholders only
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
        """Uris of ``type_`` whose create fingerprint is ``fingerprint``, however long ago they were made."""
        rows = self._all(tuple[str], "SELECT uri FROM node WHERE type = ? AND create_fp = ? ORDER BY uri", [type_, fingerprint])
        return [r[0] for r in rows]

    def same_body(self, type_: str, digest: str) -> list[str]:
        """The uris of the entities of ``type_`` whose body digests to ``digest``."""
        return [
            r[0] for r in self._all(tuple[str], "SELECT uri FROM node WHERE type = ? AND body_digest = ? ORDER BY uri", [type_, digest])
        ]
