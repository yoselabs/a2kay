from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.core import version
from a2kay.core.sensitivity import FULL
from a2kay.vaultfiles.identity import type_of
from a2kay.vaultfiles.walk import iter_indexable, read_document, stamp_of

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from a2kay.core.events import ChangeOp
    from a2kay.core.schema import EntityType
    from a2kay.services.graph.store import GraphStore, Node
    from a2kay.services.indexes import IndexSet
    from a2kay.vaultfiles.walk import FileStamp


@dataclass
class ReconcileReport:
    created: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    orphan: list[str] = field(default_factory=list)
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
    return type_of(rel, {}, schemas) is not None


def scan(vault: Path, schemas: dict[str, EntityType], store: GraphStore, *, paths: Sequence[str] | None = None) -> ReconcileReport:
    report = ReconcileReport()

    if paths is None:
        nodes = store.all_nodes(visibility=FULL)
    else:
        paths, nodes = _expand(vault, store, paths)
    stamps = store.file_stamps(paths)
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
        stamp = stamp_of(path)
        if stamp is not None and stamps.get(rel) == stamp:
            continue
        doc = read_document(vault, rel)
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
    nodes = store.nodes_at_paths(paths)
    exact = {n.path for n in nodes}
    files: list[str] = []
    for rel in paths:
        target = vault / rel
        if target.is_dir():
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
    report = scan(vault, schemas, store, paths=paths)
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
