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

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.core import file_pattern as fp
from a2kay.core import frontmatter_io, version

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.events import ChangeOp
    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.indexes import IndexSet

log = logging.getLogger(__name__)


@dataclass
class ReconcileReport:
    created: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    orphan: list[str] = field(default_factory=list)

    @property
    def summary(self) -> dict[str, int]:
        return {
            "created": len(self.created),
            "modified": len(self.modified),
            "deleted": len(self.deleted),
            "orphan": len(self.orphan),
        }


# The identity kernel file (ADR 0016), config-like and read by path — never an orphan.
_IDENTITY_KERNEL = "Profile/me.md"


def _identify(rel: str, schemas: dict[str, EntityType]) -> bool:
    """True if ``rel`` matches any registered file_pattern."""
    return any(fp.reverse_match(s.file_pattern, rel) is not None for s in schemas.values())


def scan(vault: Path, schemas: dict[str, EntityType], store: GraphStore) -> ReconcileReport:
    """Diagnose divergence between the vault and the graph (no mutation)."""
    report = ReconcileReport()

    indexed_by_path = {n.path: n for n in store.all_nodes() if n.path}
    seen_paths: set[str] = set()

    for path in vault.rglob("*.md"):
        if not path.is_file() or path.name.endswith(".distilled.md"):
            continue
        rel = str(path.relative_to(vault))
        # Skip a2kay's own config tree.
        if rel.startswith(".a2kay/"):
            continue
        seen_paths.add(rel)

        if not _identify(rel, schemas):
            # The identity kernel (ADR 0016) is path-based config read by
            # `admin.profile_get`, not browsable content. On a kernel-only vault
            # (no `profile` kind) it must not be flagged as an orphan. When the
            # `profile` kind is installed (k pack), `_identify` matches it and
            # this branch is never reached.
            if rel == _IDENTITY_KERNEL:
                continue
            report.orphan.append(rel)
            continue

        node = indexed_by_path.get(rel)
        if node is None:
            report.created.append(rel)
            continue
        try:
            current = version.compute_version(frontmatter_io.read(path))
        except Exception:  # noqa: BLE001 — non-conforming YAML is tolerated, not an error
            log.debug("reconcile skipped %s", path, exc_info=True)
            continue
        if node.content_hash != current:
            report.modified.append(rel)

    for indexed_path in indexed_by_path:
        if indexed_path not in seen_paths:
            report.deleted.append(indexed_path)

    return report


def reconcile(
    vault: Path,
    schemas: dict[str, EntityType],
    store: GraphStore,
    indexes: IndexSet,
    *,
    on_change: Callable[[str, str, str, ChangeOp], None] | None = None,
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
    report = scan(vault, schemas, store)
    # Read a deleted entity's identity BEFORE the refresh prunes its node — after it,
    # there is nothing left to name in the event.
    if on_change is not None:
        for node in store.nodes_at_paths(report.deleted):
            on_change(node.type, node.id, node.uri, "deleted")
    indexes.apply(changed=[*report.created, *report.modified], removed=report.deleted)

    if on_change is not None:
        by_path = {n.path: n for n in store.all_nodes() if n.path}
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
