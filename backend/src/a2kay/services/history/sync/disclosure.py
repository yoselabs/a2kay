from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ruamel.yaml import YAMLError

from a2kay.core.error_root import A2KayError
from a2kay.core.sensitivity import NORMAL, rank
from a2kay.vaultfiles.walk import read_document

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph.store import GraphReads, Node

_MAX_DEPTH = 64


@dataclass(frozen=True)
class FileDisclosure:
    count: int | None
    named: tuple[str, ...]

    @property
    def summary(self) -> str:
        if self.count is None:
            return "affected file count unavailable; all file names withheld"
        names = f"; unrestricted files: {', '.join(self.named)}" if self.named else ""
        return f"{self.count} file(s) affected{names}; {self.count - len(self.named)} withheld"


def disclose_files(
    vault: Path, paths: Sequence[str], graph: GraphReads | None = None, schemas: Mapping[str, EntityType] | None = None
) -> FileDisclosure:
    named = []
    if graph is not None and schemas is not None:
        for path in paths:
            try:
                nodes = graph.nodes_at_paths([path])
                if nodes and all(_public_node(vault, graph, schemas, node, frozenset()) for node in nodes):
                    named.append(path)
            except (OSError, ValueError, sqlite3.Error, YAMLError, A2KayError):
                continue
    return FileDisclosure(len(paths), tuple(named))


def _public_node(vault: Path, graph: GraphReads, schemas: Mapping[str, EntityType], node: Node, seen: frozenset[str]) -> bool:
    if node.uri in seen or len(seen) >= _MAX_DEPTH or not NORMAL.admits(node.sensitivity_eff) or not node.path:
        return False
    if not _public_document(vault, node.path):
        return False
    schema = schemas.get(node.type)
    captures = schema.placement.match(node.path) if schema is not None else None
    if captures is None or schema is None or rank(schema.sensitivity) != 0:
        return False
    parents = [edge.target_uri for edge in graph.outgoing(node.uri) if edge.edge_type == "contained_in"]
    if node.derived_from is not None:
        parents.append(node.derived_from)
    parent_path = captures.get("parent_path")
    parent_matched = not parent_path
    for uri in parents:
        parent = graph.get_node(uri) if uri is not None else None
        if parent is None or not _public_node(vault, graph, schemas, parent, seen | {node.uri}):
            return False
        if parent.path and parent.path.rpartition("/")[0] == parent_path:
            parent_matched = True
    return parent_matched


def _public_document(vault: Path, rel: str) -> bool:
    path = vault / rel
    if not path.resolve().is_relative_to(vault.resolve()):
        return False
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        return False
    frontmatter = lines[1 : lines[1:].index("---") + 1]
    if any(line.startswith(("<<<<<<<", "=======", ">>>>>>>", "|||||||")) for line in frontmatter):
        return False
    doc = read_document(vault, rel)
    if doc is None:
        return False
    level = doc.frontmatter.get("sensitivity")
    return level is None or (isinstance(level, str) and rank(level) == 0)
