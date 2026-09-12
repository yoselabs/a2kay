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
from a2kay.services.graph_indexer import index_vault

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.events import ChangeOp
    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import GraphStore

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
    *,
    on_change: Callable[[str, str, str, ChangeOp], None] | None = None,
) -> ReconcileReport:
    """Scan, then re-index so the graph reflects the current vault.

    Orphans are reported but NOT moved. Deletions are reflected by re-index
    (their nodes drop out); created/modified files get indexed in.

    When ``on_change`` is given it is called once per created/modified/deleted
    divergence (NOT orphans) as ``on_change(type, id, uri, op)`` with the op
    mapped ``created→created``, ``modified→updated``, ``deleted→deleted``. The
    graph node is the authority on (type, id, uri): deleted identity is read
    BEFORE the node is pruned, created/modified identity AFTER re-index. This
    feeds the change bus (a2kay-reactive-reconcile) so out-of-band edits fire
    triggers; the reconciler itself stays decoupled from the bus.
    """
    report = scan(vault, schemas, store)
    # Prune nodes whose files vanished (index_vault only upserts, never deletes).
    deleted_set = set(report.deleted)
    for node in store.all_nodes():
        if node.path in deleted_set:
            if on_change is not None:
                on_change(node.type, node.id, node.uri, "deleted")
            store.delete_edges_from(node.uri)
            # Sweep the node's reified statement nodes too (reify-statements D7): they are
            # fileless and derived, so once the owner's file is gone no reindex can reach
            # them — the delete path must prune them (and their about/supported_by edges +
            # basis props) explicitly, or they orphan.
            store.delete_derived_from(node.uri)
            store.delete_node(node.uri)
    # Incremental (changed_only): deletions were just pruned above; the remaining
    # divergences are out-of-band content edits, which changed_only re-indexes
    # (their content hash differs) while skipping the untouched majority. A full
    # re-derivation here was O(vault^2) — every fs-watcher event (and each of the
    # server's own writes, which the watcher also sees) re-derived every entity's
    # edges, which at thousands of nodes pinned every core. Explicit whole-graph
    # rebuilds stay available via admin.reindex (changed_only=False).
    index_vault(vault, schemas, store, changed_only=True)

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
