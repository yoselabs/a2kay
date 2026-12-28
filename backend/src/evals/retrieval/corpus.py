"""The retrieval corpus and the entities its ranking judgments name."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Entity:
    """One entity file: who it is (`ref`), where, and what it says."""

    key: str
    type: str
    id: str
    path: str
    fields: dict[str, object]
    body: str
    anchor: bool

    @property
    def ref(self) -> str:
        return f"{self.type}/{self.id}"

    @property
    def title(self) -> str:
        return str(self.fields.get("title") or self.id)

    @property
    def parent(self) -> str | None:
        """The key of the anchor this entity sits under, if any."""
        parent = self.fields.get("_parent")
        return parent if isinstance(parent, str) else None


@dataclass
class Corpus:
    """What the eval vault holds, by key and by ref."""

    entities: dict[str, Entity] = field(default_factory=dict)

    def add(self, entity: Entity) -> None:
        if entity.key in self.entities or any(e.ref == entity.ref for e in self.entities.values()):
            msg = f"retrieval eval: {entity.key} ({entity.ref}) written twice"
            raise ValueError(msg)
        self.entities[entity.key] = entity

    def ref(self, key: str) -> str:
        return self.entities[key].ref

    def by_ref(self) -> dict[str, Entity]:
        return {e.ref: e for e in self.entities.values()}

    @property
    def anchors(self) -> list[Entity]:
        return [e for e in self.entities.values() if e.anchor]

    @property
    def filler(self) -> list[Entity]:
        return [e for e in self.entities.values() if not e.anchor]
