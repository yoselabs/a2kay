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
from a2kay.core.uri import EntityURI, canonical_id
from a2kay.services.ontology_store import require_type

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import GraphStore


def resolve_entity_path(vault: Path, schemas: dict[str, EntityType], graph: GraphStore, type_: str, id_: str) -> Path:
    """Resolve ``(type, id)`` to its file via the graph node, else by file pattern.

    Raises ``UnknownTypeError`` for an unregistered type (with the registered
    set) and ``NotFoundError`` for a registered type whose file is missing.
    """
    schema = require_type(schemas, type_)
    # Canonical, per ADR 0032: the node table is keyed on the unpadded form, so a
    # padded id (`0036`) must resolve to the same node as `36`.
    node = graph.get_node(str(EntityURI(type=type_, id=canonical_id(id_))))
    if node is not None and node.path is not None:
        path = vault / node.path
        if path.exists():
            return path
    if "parent_path" not in set(fp.placeholders(schema.file_pattern)):
        candidate = vault / fp.resolve(schema.file_pattern, {"id": id_, "slug": id_, "n": id_})
        if candidate.exists():
            return candidate
    msg = f"not_found: {type_}/{id_}"
    raise NotFoundError(msg)


def read_entity_markdown(vault: Path, schemas: dict[str, EntityType], graph: GraphStore, type_: str, id_: str) -> str:
    """Return the entity's canonical on-disk markdown (verbatim file content)."""
    return resolve_entity_path(vault, schemas, graph, type_, id_).read_text(encoding="utf-8")
