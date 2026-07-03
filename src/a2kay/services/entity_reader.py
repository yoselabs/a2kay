"""Shared entity path resolution + markdown read (a2kay-mcp-resources).

One place resolves ``(kind, id)`` to its on-disk file, used by both
``EntityRouter.read`` (which parses the file) and the
``kay://entity/{kind}/{id}`` MCP resource (which returns its markdown). Sharing
the resolver keeps the verb and the resource from drifting onto different files.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core import file_pattern as fp
from a2kay.core.typed_errors import NotFoundError
from a2kay.core.uri import EntityURI

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import KindSchema
    from a2kay.services.graph_store import GraphStore


def resolve_entity_path(vault: Path, schemas: dict[str, KindSchema], graph: GraphStore, kind: str, id: str) -> Path:
    """Resolve ``(kind, id)`` to its file via the graph node, else by file pattern.

    Raises ``NotFoundError`` for an unregistered kind or a missing file.
    """
    schema = schemas.get(kind)
    if schema is None:
        raise NotFoundError(f"kind not registered: {kind}")
    node = graph.get_node(str(EntityURI(kind=kind, id=id)))
    if node is not None and node.path is not None:
        path = vault / node.path
        if path.exists():
            return path
    if "parent_path" not in set(fp.placeholders(schema.file_pattern)):
        candidate = vault / fp.resolve(schema.file_pattern, {"id": id, "slug": id, "n": id})
        if candidate.exists():
            return candidate
    raise NotFoundError(f"not_found: {kind}/{id}")


def read_entity_markdown(vault: Path, schemas: dict[str, KindSchema], graph: GraphStore, kind: str, id: str) -> str:
    """Return the entity's canonical on-disk markdown (verbatim file content)."""
    return resolve_entity_path(vault, schemas, graph, kind, id).read_text(encoding="utf-8")
