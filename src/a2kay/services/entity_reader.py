"""Shared entity path resolution + markdown read (a2kay-mcp-resources).

One place resolves ``(type, id)`` to its on-disk file, used by both
``EntityRouter.read`` (which parses the file) and the
``kay://entity/{type}/{id}`` MCP resource (which returns its markdown). Sharing
the resolver keeps the verb and the resource from drifting onto different files.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core import file_pattern as fp
from a2kay.core.typed_errors import NotFoundError
from a2kay.core.uri import EntityURI

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import GraphStore


def resolve_entity_path(vault: Path, schemas: dict[str, EntityType], graph: GraphStore, entity_type: str, id: str) -> Path:
    """Resolve ``(type, id)`` to its file via the graph node, else by file pattern.

    Raises ``NotFoundError`` for an unregistered type or a missing file.
    """
    schema = schemas.get(entity_type)
    if schema is None:
        raise NotFoundError(f"type not registered: {entity_type}")
    node = graph.get_node(str(EntityURI(entity_type=entity_type, id=id)))
    if node is not None and node.path is not None:
        path = vault / node.path
        if path.exists():
            return path
    if "parent_path" not in set(fp.placeholders(schema.file_pattern)):
        candidate = vault / fp.resolve(schema.file_pattern, {"id": id, "slug": id, "n": id})
        if candidate.exists():
            return candidate
    raise NotFoundError(f"not_found: {entity_type}/{id}")


def read_entity_markdown(vault: Path, schemas: dict[str, EntityType], graph: GraphStore, entity_type: str, id: str) -> str:
    """Return the entity's canonical on-disk markdown (verbatim file content)."""
    return resolve_entity_path(vault, schemas, graph, entity_type, id).read_text(encoding="utf-8")
