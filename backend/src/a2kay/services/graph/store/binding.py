"""Resolution and binding: what a written name means from where it is written, and the pass that binds every waiting reference."""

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
    """Link resolution (the ``RefResolver`` protocol) and the whole binding step, owned by the store."""

    # --- RefResolver protocol (consumed by ValidationService) -------------

    @whole
    def resolve(
        self,
        link_text: str,
        source_type: str,
        *,
        kinds: Collection[str] | None = None,
        scope: str | None = None,
    ) -> tuple[str | None, list[tuple[str, float]]]:
        """Resolve ``link_text`` to a node URI.

        The text is normalized by :func:`~a2kay.core.uri.resolution_key` and matched
        against ``node_key``, which holds every key a node answers to, normalized by the
        same function (``type/id``, id, title, aliases, legal name, handle — ADR 0030, 0050).
        A ``type/id`` anchor is exact and unambiguous across types, and ``[[085]]`` binds
        id 85. ``kinds`` narrows the candidates to those types (a ``link[org]``
        field looks only among orgs).

        Any other text is a *name*, read lexically (:mod:`a2kay.core.vault.scope`): ``scope`` is
        the ref of the entity writing (what sits under it is the first level) or of the
        parent a new entity will sit under, and the first level outward with exactly one
        match binds; a level with several is ambiguous and stays waiting (ADR 0006).
        ``None``: nobody is writing, so the vault root first, then a unique match anywhere.
        Derived nodes answer to no key, so an inline item is never a match.

        Returns ``(uri, candidates)``; ``candidates`` is non-empty only on ambiguity.
        """
        del source_type  # the scope arrives as `kinds`; kept for the RefResolver protocol
        key = resolution_key(link_text)
        bound, several = self._choose(key, self._candidates(key, kinds), scope, {})
        if bound is None and not several:
            # Nothing answers to the text as a name: it may be a placement path (``person/robin/docs/rota``).
            along = [u for u in self.along_path(key) if not kinds or u.split("/")[-2] in kinds]
            return (along[0], []) if len(along) == 1 else (None, [(u, 1.0) for u in along])
        return bound, several

    @whole
    def along_path(self, text: str) -> list[str]:
        """The uris a placement path spells: ``type/parent/…/id``, the entity ``id`` that sits under ``type/parent``.

        A child is addressed by its own ``type/id``; the path its file sits at names the same entity by
        the ancestor it hangs from (``person/robin/docs/rota`` is ``doc/rota`` under ``person/robin``) and
        its id. The folders between are placement, not identity, and are ignored. Fewer than three
        segments is no path: ``type/id`` is exact and a lone name is a name. Sorted; empty for no match.
        """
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
        """The match among ``uris`` for ``key``: an exact ``type/id`` binds, a name is read from ``scope`` outward.

        ``parents`` caches each ref's parent ref across one binding pass.
        """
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
        """The one of ``uris`` a name means from ``scope`` (see :meth:`resolve`), else the ambiguous ones."""
        refs = [anchor_of(u) for u in uris]
        parents: dict[str, str] = {}
        self._learn_parents(refs, parents)
        bound, several = lexical.choose(
            {ref: parents.get(ref, "") for ref in refs}, levels=None if scope is None else self._levels(scope, parents)
        )
        return (uri_of(bound) if bound is not None else None), [uri_of(r) for r in several]

    def _learn_parents(self, refs: Sequence[str], parents: dict[str, str]) -> None:
        """Fill ``parents`` (ref → the ref of what contains it, ``""`` for none) for ``refs``."""
        unknown = [r for r in refs if r not in parents]
        if not unknown:
            return
        rows = self._all(
            tuple[str, str | None],
            f"SELECT source_uri, target_uri FROM edge WHERE edge_type = 'contained_in' AND source_uri IN {JSON_LIST}",  # noqa: S608 — constants only
            [as_json(uri_of(r) for r in unknown)],
        )
        parents.update(dict.fromkeys(unknown, ""))
        parents.update({anchor_of(s): anchor_of(t) for s, t in rows if t is not None})

    def _levels(self, scope: str, parents: dict[str, str]) -> list[str]:
        """``scope`` and every scope around it, innermost first, ending with the vault root."""
        levels: list[str] = []
        ref = scope
        while ref and ref not in levels:
            levels.append(ref)
            self._learn_parents([ref], parents)
            ref = parents.get(ref, "")
        return [*levels, ""]

    def _container_at_path(self, rel_path_prefix: str, container_types: Collection[str]) -> str | None:
        """The container entity that OWNS the directory ``rel_path_prefix``, if indexed.

        The parent of a child whose ``file_pattern`` carries a ``{parent_path}``
        capture. Two conditions, and both were missing from the "path under the prefix,
        ``LIMIT 1``" lookup this replaces:

        - **Directly inside.** The old pattern matched at any depth, so a child at
          ``Projects/alpha/decisions/pick.md`` matched its own parent prefix and was
          bound ``contained_in`` ITSELF whenever its parent had not been indexed yet —
          and stayed that way, because its content hash never changes and no later
          pass re-derives it.
        - **A container.** Every entity directly inside the directory was a candidate,
          including the leaf companions the kernel auto-emits (a ``timeline`` sits
          beside every project's ``README.md``). ``README.md`` won on ASCII order, and
          ``LIMIT 1`` has no ``ORDER BY`` to make even that a rule.

        ``container_types`` comes from the ontology, where shape is declared
        (``EntityType.shape``) — asked, rather than inferred from a filename
        convention. Ordered, so the answer does not depend on scan order.
        """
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
            """,  # noqa: S608 — placeholders only; every value binds
            [len(rel_path_prefix) + 1, f"{rel_path_prefix}/", len(rel_path_prefix) + 2, *container_types],
        )
        return rows[0][0] if rows else None

    def bind_all_pending(self, scopes: Mapping[tuple[str, str], Collection[str]] | None = None, *, everything: bool = False) -> int:
        """Bind every waiting reference that now has exactly one match. Returns the count.

        The whole resolution step, owned by the store. Extraction emits rows keyed on the
        text as written and this runs once after the walk, so a unit's output is a
        function of its own file and nothing else.

        ``scopes`` maps ``(source kind, edge_type)`` to the kinds that field accepts —
        built from the ontology by the indexer, so the store imports none. A pair with no
        scope (a body mention, an undeclared field, ``link[any]``) looks in every kind.
        A name is read from where it is written (:meth:`resolve`), so a waiting reference is
        resolved per source entity; the entities that answer to a key are looked up once.

        Only the references whose answer this pass could have changed are tried (a2kay-1mdi).
        A reference is answered from its text, its writer's place in the containment tree and
        the entities that answer to that text, so the ones tried are those written or
        unbound this pass, those naming a key that a node gained or lost, and those whose
        writer or candidates sit under a container that moved. A reference to a page nobody
        wrote waits forever, and trying every one on every write made a write cost the
        vault. ``everything`` (a whole-vault walk), the first bind in a process and a change
        of ``scopes`` try every waiting reference.
        """
        under = tuple(sorted((pair, tuple(sorted(kinds))) for pair, kinds in (scopes or {}).items()))
        whole = everything or under != self._bound_under
        # A name is read from where it is written, so a node that changed container is seen
        # from elsewhere than before, and reads from elsewhere: a reference bound to it, or
        # past it to a namesake that was out of sight, and the ones it writes, bind differently
        # now. Its subtree moved with it.
        below = self._below(self._moved)
        self._unbind(targets=sorted(self._changed_nodes), keys=sorted(self._changed_keys | self._keys_of_many(below)), sources=below)
        waiting = f"""
            SELECT DISTINCT e.source_uri, n.type, e.edge_type, e.key
            FROM {{rows}} JOIN node n ON n.uri = e.source_uri
            WHERE e.target_uri IS NULL AND e.origin IN {AUTHORED_SQL}
            """  # noqa: S608 — a constant predicate only
        if whole:
            groups = self._all(tuple[str, str, str, str], waiting.format(rows="edge e"))
        else:
            keys = self._changed_keys | self._keys_of_many(below)
            # Driven from the lists (CROSS JOIN fixes the order): left to itself the planner
            # reads every waiting row and filters, which is the cost this removes.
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
        # Only now is what this pass touched settled: a pass that raised above leaves it owed to the next.
        self._changed_nodes.clear()
        self._changed_keys.clear()
        self._written.clear()
        self._bound_under = under
        return bound

    def _keys_of_many(self, uris: Collection[str]) -> set[str]:
        if not uris:
            return set()
        sql = f"SELECT key FROM node_key WHERE node_uri IN {JSON_LIST}"  # noqa: S608 — constants only
        return {r[0] for r in self._all(tuple[str], sql, [as_json(uris)])}

    def _below(self, uris: Collection[str]) -> set[str]:
        """``uris`` and everything contained in them, at any depth (bounded like every descent)."""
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
            """,  # noqa: S608 — a constant depth only; the uris bind
            [as_json(sorted(uris))],
        )
        return {r[0] for r in rows}

    def nodes_missing_containment(
        self, nestable_types: Collection[str], container_types: Collection[str] = (), *, everything: bool = False
    ) -> list[tuple[str, str, str]]:
        """``(uri, type, path)`` for each file-backed node of a NESTABLE type with no
        ``contained_in`` edge that this pass may have given one.

        A child is indexed once and then skipped forever by the content-hash check, so
        the moment its parent appears is a moment the child is NOT being walked. The
        walk alone can therefore never bind it, which is why this asks beyond the walk:
        the nodes upserted since the last bind, the nodes whose edges were cleared to be
        derived again (an unchanged file walked by a pass that skips nothing), and the nodes in the folder of each
        container upserted since — the only two ways a node gains a container
        (a2kay-1mdi: asking every node cost the vault on every write). ``everything``
        (a whole-vault walk), the first ask in a process and a change of the types ask every node.

        ``nestable_types`` are the types whose ``file_pattern`` carries a
        ``{parent_path}`` — without that filter a flat vault returns EVERY node on
        every write, since a top-level entity has no container and never will.
        """
        if not nestable_types:
            return []
        placeholders = ", ".join("?" for _ in nestable_types)
        missing = f"""
            SELECT n.uri, n.type, n.path FROM {{rows}}
            WHERE n.path IS NOT NULL AND n.derived_from IS NULL
              AND +n.type IN ({placeholders}) AND {{within}}
              AND NOT EXISTS (SELECT 1 FROM edge e WHERE e.source_uri = n.uri AND e.edge_type = 'contained_in')
            """  # noqa: S608 — placeholders only; every value binds
        under = (tuple(sorted(nestable_types)), tuple(sorted(container_types)))
        whole = everything or under != self._contained_under
        self._asked_under = under  # taken as asked once the pass derives, not before it has bound anything
        if whole:
            rows = self._all(tuple[str, str, str], missing.format(rows="node n", within="1"), list(nestable_types))
            return [(r[0], r[1], r[2]) for r in rows]
        found: dict[str, tuple[str, str, str]] = {}
        # `+n.type` keeps the planner off the type index, which reads every node of the kind.
        for r in self._all(
            tuple[str, str, str],
            missing.format(rows="json_each(?) j CROSS JOIN node n ON n.uri = j.value", within="1"),
            # A node whose edges were cleared to be derived again lost its container with them, upserted or not.
            [as_json(sorted(self._upserted | self._moved)), *nestable_types],
        ):
            found[r[0]] = (r[0], r[1], r[2])
        paths: list[tuple[str]] = (
            self._all(
                tuple[str],
                f"SELECT path FROM node WHERE uri IN {JSON_LIST} AND path IS NOT NULL AND type IN ({', '.join('?' for _ in container_types)})",  # noqa: S608, E501 — constants and placeholders only
                [as_json(sorted(self._upserted)), *container_types],
            )
            if container_types
            else []
        )
        for row in paths:
            folder = row[0].rpartition("/")[0]
            low, high = (f"{folder}/", f"{folder}0") if folder else ("", "\U0010ffff")  # "0" is the character after "/"
            for r in self._all(
                tuple[str, str, str], missing.format(rows="node n", within="n.path >= ? AND n.path < ?"), [*nestable_types, low, high]
            ):
                found[r[0]] = (r[0], r[1], r[2])
        return list(found.values())

    def bind_containment(self, pairs: Iterable[tuple[str, str]], container_types: Collection[str]) -> int:
        """Emit a ``contained_in`` edge for each ``(child_uri, parent_path)``. Returns the count.

        Containment resolves by PATH, not by name, so it is not a waiting reference: the
        row is written already bound, with the parent's path as its key. It is still a
        lookup against other entities' rows, so it runs here, after the walk, rather than
        inside extraction. Distinct paths are looked up once: a project's twenty children
        all name the same parent.

        A child whose parent is not indexed yet gets NO edge, rather than a wrong one.
        """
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
        """Set the target of every waiting ``(source, edge_type, key)`` row — one
        statement. Only ``target_uri`` changes; how the reference was written stays."""
        if not bindings:
            return 0
        # One keyed update per binding, on the edge's key: a join against the list let the
        # planner read every waiting row to find them (a2kay-1mdi).
        with self._lock:
            cursor = self._conn.executemany(
                f"""
                UPDATE edge SET target_uri = ?
                WHERE source_uri = ? AND edge_type = ? AND key = ? AND target_uri IS NULL AND origin IN {AUTHORED_SQL}
                """,  # noqa: S608 — constants only; every value binds
                [(uri, source, edge_type, key) for source, edge_type, key, uri in bindings],
            )
            return cursor.rowcount
