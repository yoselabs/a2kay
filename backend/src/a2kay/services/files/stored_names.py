"""The names a write's links point at, read from the store and the graph."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from a2kay.core.sensitivity import FULL
from a2kay.core.typed_errors import (
    InvalidArgumentError,
    NotFoundError,
    UnknownTypeError,
)
from a2kay.core.uri import parse_anchor

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.uri import EntityURI
    from a2kay.services.excerpts import RecordText
    from a2kay.services.graph.store import GraphStore


class _EntityReads(Protocol):
    """The slice of the entity store a name lookup reads."""

    def get(self, ref: EntityURI) -> Entity: ...

    def record_text(self, ref: EntityURI) -> RecordText | None: ...


class StoredNames:
    """The names a write's links point at, read from the store and the graph (``content_checks`` ``NameIndex``)."""

    def __init__(self, store: _EntityReads, graph: GraphStore, vault: Path) -> None:
        self._store = store
        self._graph = graph
        self.vault = vault

    def entity(self, ref: str) -> Entity | None:
        try:
            return self._store.get(parse_anchor(ref))
        except (NotFoundError, InvalidArgumentError, UnknownTypeError):
            return None

    def holders(self, name: str) -> set[str]:
        return {node.anchor for node in self._graph.nodes_named(name, visibility=FULL)}

    def first_name_holders(self, first_name: str) -> dict[str, str]:
        nodes = self._graph.nodes_prefixed(f"{first_name} ", visibility=FULL, limit=None)
        return {node.anchor: node.title or node.anchor for node in nodes if node.type == "person"}

    def record_text(self, ref: str) -> RecordText | None:
        try:
            return self._store.record_text(parse_anchor(ref))
        except (NotFoundError, InvalidArgumentError, UnknownTypeError):
            return None
