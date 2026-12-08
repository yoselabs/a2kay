"""Effective sensitivity: derived from each node's own mark, its kind, its container and its owner (entity-sensitivity D3)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.graph.store.base import StoreBase
from a2kay.services.graph.store.sql import JSON_LIST, MAX_CONTAINMENT_DEPTH, as_json

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence


class DerivationStore(StoreBase):
    """The pass that settles every node's effective level, and what the search index takes from it."""

    def derive_sensitivity(self, kind_levels: Mapping[str, int], *, everything: bool = False) -> dict[str, int]:
        """Re-derive the effective levels this pass could have moved; return the ones that changed.

        Effective = max(own, its kind's default in ``kind_levels``, parent's effective,
        owner's effective): containment passes a level down, an inline item takes its
        owner's, a link passes nothing. The kind default is read here, not stored, so an
        ontology edit takes effect on the next pass without re-indexing a file.

        A level depends on the node's own mark and kind, and on its container and owner, so
        only the nodes upserted or re-parented since the last derive are recomputed, and a
        level is passed down only where it moved (a2kay-1mdi): reading every node on every
        write made a write cost the vault. ``everything`` (a whole-vault walk), the first
        derive in a process and a change of ``kind_levels`` recompute every node. A re-mark
        or a re-parent needs no cascade of its own. The changes accumulate until
        :meth:`take_level_changes`.
        """
        under = tuple(sorted(kind_levels.items()))
        if everything or under != self._derived_under:
            changed = self._derive_all(kind_levels)
        else:
            changed = self._derive_from(kind_levels, self._upserted, self._upserted | self._moved)
        if changed:
            with self._lock:
                self._conn.executemany(
                    "UPDATE node SET sensitivity_eff = ? WHERE uri = ?", [(level, uri) for uri, level in changed.items()]
                )
            self._level_changes.update(changed)
        self._derived_under = under
        self._contained_under = self._asked_under
        self._upserted = set()
        self._moved = set()
        return changed

    def _derive_all(self, kind_levels: Mapping[str, int]) -> dict[str, int]:
        """Every node's level: one read of the nodes and the bound ``contained_in`` edges."""
        own: dict[str, int] = {}
        stored: dict[str, int] = {}
        up: dict[str, list[str]] = {}
        for uri, type_, own_rank, eff_rank, owner in self._all(
            tuple[str, str, int, int, str | None], "SELECT uri, type, sensitivity_own, sensitivity_eff, derived_from FROM node"
        ):
            own[uri], stored[uri] = max(own_rank, kind_levels.get(type_, 0)), eff_rank
            if owner:
                up.setdefault(uri, []).append(owner)
        for source, target in self._all(
            tuple[str, str], "SELECT source_uri, target_uri FROM edge WHERE edge_type = 'contained_in' AND target_uri IS NOT NULL"
        ):
            up.setdefault(source, []).append(target)
        derived: dict[str, int] = {}

        def eff(uri: str, depth: int = 0) -> int:
            if uri in derived:
                return derived[uri]
            level = own.get(uri, 0)
            if depth < MAX_CONTAINMENT_DEPTH:
                for parent in up.get(uri, ()):
                    if parent in own and parent != uri:
                        level = max(level, eff(parent, depth + 1))
            derived[uri] = level
            return level

        return {uri: eff(uri) for uri in own if eff(uri) != stored[uri]}

    def _derive_from(self, kind_levels: Mapping[str, int], upserted: Collection[str], seeds: Collection[str]) -> dict[str, int]:
        """The levels of ``seeds``, then of what they pass a level to while a level moves.

        A level depends on the node's own mark, its container and its owner, so a seed is
        recomputed from those and its children are recomputed in turn: after every
        ``upserted`` node (an upsert already raised the stored level to the node's own
        mark, so comparing with it would hide a mark the children never saw), and after any
        other node whose level moved. One round reads a whole frontier in one query.
        """
        levels: dict[str, int] = {}  # this pass's answers, ahead of the stored column
        changed: dict[str, int] = {}
        frontier, always = set(seeds), set(upserted)
        for _round in range(MAX_CONTAINMENT_DEPTH * 2):
            if not frontier:
                break
            rows = self._all(
                tuple[str, str, int, int, str | None, str | None],
                f"""
                SELECT n.uri, n.type, n.sensitivity_own, n.sensitivity_eff, n.derived_from, e.target_uri
                FROM node n LEFT JOIN edge e
                  ON e.source_uri = n.uri AND e.edge_type = 'contained_in' AND e.target_uri IS NOT NULL
                WHERE n.uri IN {JSON_LIST}
                """,  # noqa: S608 — constants only; the uris bind
                [as_json(sorted(frontier))],
            )
            above = {p for r in rows for p in (r[4], r[5]) if p is not None} - levels.keys()
            stored_above: dict[str, int] = {}
            if above:
                lookup = f"SELECT uri, sensitivity_eff FROM node WHERE uri IN {JSON_LIST}"  # noqa: S608 — constants only
                stored_above = dict(self._all(tuple[str, int], lookup, [as_json(sorted(above))]))
            fresh: dict[str, int] = {}
            stored: dict[str, int] = {}
            for uri, type_, own_rank, eff_rank, owner, parent in rows:
                level = max(fresh.get(uri, 0), own_rank, kind_levels.get(type_, 0))
                for up in (owner, parent):
                    if up is not None and up != uri:
                        level = max(level, levels.get(up, stored_above.get(up, 0)))
                fresh[uri], stored[uri] = level, eff_rank
            moved: list[str] = []  # whose level moved: what they pass it to is next
            for uri, level in fresh.items():
                if level != stored[uri]:
                    changed[uri] = level
                elif uri in changed:  # recomputed back to what is stored
                    del changed[uri]
                if level != levels.get(uri, stored[uri]) or uri in always:
                    moved.append(uri)
                levels[uri] = level
            frontier = self._passes_level_to(moved)
            always = set()
        return changed

    def _passes_level_to(self, uris: Sequence[str]) -> set[str]:
        """What ``uris`` pass a level down to: the nodes contained in them and their inline items."""
        if not uris:
            return set()
        rows = self._all(
            tuple[str],
            f"""
            SELECT source_uri FROM edge WHERE edge_type = 'contained_in' AND target_uri IN {JSON_LIST}
            UNION SELECT uri FROM node WHERE derived_from IN {JSON_LIST}
            """,  # noqa: S608 — constants only; the uris bind
            [as_json(uris), as_json(uris)],
        )
        return {r[0] for r in rows}

    def take_level_changes(self) -> dict[str, int]:
        """The effective levels that moved since the last call, by uri; clears them."""
        changes = self._level_changes
        self._level_changes = {}
        return changes

    def levels(self, uris: Sequence[str]) -> dict[str, int]:
        """Each indexed uri's effective rank — what the search index stamps a chunk with."""
        if not uris:
            return {}
        rows = self._all(tuple[str, int], f"SELECT uri, sensitivity_eff FROM node WHERE uri IN {JSON_LIST}", [as_json(uris)])  # noqa: S608 — constants only
        return dict(rows)
