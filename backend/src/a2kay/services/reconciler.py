"""Reconciler — detect divergence between on-disk files and the graph index.

a2kay is files-canonical: people edit in Obsidian, sync via git, drag files
around. The reconciler is how a2kay catches up with edits made outside its own
write path (ADR 0022). It classifies every divergence and re-indexes, but it
NEVER moves or renames a file on its own — a ``file_pattern`` violation is
reported as an ``orphan`` for the user to resolve (the Logseq lesson).

Categories:

- ``created``  — a vault file that resolves to a type but has no graph node yet
- ``modified`` — a node whose on-disk content hash differs from the indexed one
- ``deleted``  — a graph node whose file no longer exists
- ``orphan``   — a vault ``.md`` that matches no registered ``file_pattern``

``scan`` is pure diagnosis; ``reconcile`` runs the scan then re-indexes so the
graph reflects the current vault.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.core import version
from a2kay.core.sensitivity import FULL
from a2kay.services.files.identity import type_of
from a2kay.services.files.walk import iter_indexable, read_document, stamp_of

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from a2kay.core.events import ChangeOp
    from a2kay.core.schema import EntityType
    from a2kay.services.files.walk import FileStamp
    from a2kay.services.graph.store import GraphStore, Node
    from a2kay.services.indexes import IndexSet


@dataclass
class ReconcileReport:
    created: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    orphan: list[str] = field(default_factory=list)
    #: Files whose stamp moved while their content did not (a checkout, a stash round
    #: trip): no divergence, but their new stamp must be recorded or they parse on every
    #: start. Not part of ``summary``.
    restamped: dict[str, FileStamp] = field(default_factory=dict)

    @property
    def summary(self) -> dict[str, int]:
        return {
            "created": len(self.created),
            "modified": len(self.modified),
            "deleted": len(self.deleted),
            "orphan": len(self.orphan),
        }


def _placed(rel: str, schemas: dict[str, EntityType]) -> bool:
    """True if a registered kind places a file at ``rel`` (by its path alone)."""
    return type_of(rel, {}, schemas) is not None


def scan(vault: Path, schemas: dict[str, EntityType], store: GraphStore, *, paths: Sequence[str] | None = None) -> ReconcileReport:
    """Diagnose divergence between the vault and the graph (no mutation).

    ``paths`` (vault-relative) scopes the scan to those files: the fs-watcher knows what a
    burst touched, and hashing the whole vault to rediscover it was O(vault) per edit.
    ``None`` is the full scan (boot catch-up, ``admin.reconcile``).

    A file whose size and modified time match the stamp recorded when it was last read
    is not opened (unblock-the-loop): parsing every file was the whole cost of a start.
    Trusted as-is, so an edit that keeps both (a copy that restores the old time) is not
    seen until the file changes again.
    """
    report = ReconcileReport()

    if paths is None:
        nodes = store.all_nodes(visibility=FULL)
    else:
        paths, nodes = _expand(vault, store, paths)
    stamps = store.file_stamps(paths)
    # A derived (fileless) node may carry its subject's path; the file's own node wins.
    indexed_by_path = {n.path: n for n in sorted(nodes, key=lambda n: n.derived_from is None) if n.path}
    seen_paths: set[str] = set()

    for path in iter_indexable(vault, paths):
        rel = str(path.relative_to(vault))
        seen_paths.add(rel)

        if not _placed(rel, schemas):
            report.orphan.append(rel)
            continue

        node = indexed_by_path.get(rel)
        if node is None:
            report.created.append(rel)
            continue
        stamp = stamp_of(path)  # before the read, as the indexer takes it
        if stamp is not None and stamps.get(rel) == stamp:
            continue
        doc = read_document(vault, rel)  # non-conforming YAML is tolerated, not an error
        if doc is None:
            continue
        if node.content_hash != version.compute_version(doc):
            report.modified.append(rel)
        elif stamp is not None:
            report.restamped[rel] = stamp

    for indexed_path in indexed_by_path:
        if indexed_path not in seen_paths:
            report.deleted.append(indexed_path)

    return report


def _expand(vault: Path, store: GraphStore, paths: Sequence[str]) -> tuple[list[str], list[Node]]:
    """Scoped paths and their nodes, with folders expanded.

    The OS may report a folder, not its files: one moved in (expand to the files under
    it) or one removed (expand to the nodes indexed under it).
    """
    nodes = store.nodes_at_paths(paths)
    exact = {n.path for n in nodes}
    files: list[str] = []
    for rel in paths:
        target = vault / rel
        if target.is_dir():
            # `scan` walks these through `iter_indexable`, which applies the exclusions.
            files.extend(str(p.relative_to(vault)) for p in target.rglob("*.md"))
            nodes.extend(store.nodes_under(rel))
        elif not target.exists() and rel not in exact:
            nodes.extend(store.nodes_under(rel))
        else:
            files.append(rel)
    return files, nodes


def reconcile(
    vault: Path,
    schemas: dict[str, EntityType],
    store: GraphStore,
    indexes: IndexSet,
    *,
    on_change: Callable[[str, str, str, ChangeOp], None] | None = None,
    paths: Sequence[str] | None = None,
) -> ReconcileReport:
    """Scan, then refresh every derived model so it reflects the current vault.

    Orphans are reported but NOT moved. Deleted files have their nodes pruned;
    created/modified files are re-derived.

    Refreshing goes through ``indexes`` rather than calling the graph indexer
    directly. The fs-watcher drives this on every debounced out-of-band edit, and
    re-deriving only the graph here left an Obsidian or ``git pull`` edit's search
    chunks and embeddings stale indefinitely.

    When ``on_change`` is given it is called once per created/modified/deleted
    divergence (NOT orphans) as ``on_change(type, id, uri, op)`` with the op
    mapped ``created→created``, ``modified→updated``, ``deleted→deleted``. The
    graph node is the authority on (type, id, uri): deleted identity is read
    BEFORE the node is pruned, created/modified identity AFTER re-index. This
    feeds the change bus (a2kay-reactive-reconcile) so out-of-band edits fire
    triggers; the reconciler itself stays decoupled from the bus.
    """
    report = scan(vault, schemas, store, paths=paths)
    # Read a deleted entity's identity BEFORE the refresh prunes its node — after it,
    # there is nothing left to name in the event.
    if on_change is not None:
        for node in store.nodes_at_paths(report.deleted):
            on_change(node.type, node.id, node.uri, "deleted")
    indexes.apply(changed=[*report.created, *report.modified], removed=report.deleted)
    store.set_file_stamps(report.restamped)

    if on_change is not None:
        touched = [*report.created, *report.modified]
        by_path = {n.path: n for n in store.nodes_at_paths(touched) if n.path and n.derived_from is None}
        for rel in report.created:
            node = by_path.get(rel)
            if node is not None:
                on_change(node.type, node.id, node.uri, "created")
        for rel in report.modified:
            node = by_path.get(rel)
            if node is not None:
                on_change(node.type, node.id, node.uri, "updated")

    return report


__all__ = ["ReconcileReport", "reconcile", "scan"]
