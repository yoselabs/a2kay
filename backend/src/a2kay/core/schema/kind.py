from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal, cast

from lean_wire import is_empty, prune_dict
from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from a2kay.core.sensitivity import Level
from a2kay.core.vault_placement import Shape, VaultPlacement

if TYPE_CHECKING:
    from collections.abc import Mapping


from a2kay.core.schema.base import BodyPolicy, CheckName, Severity, Spec
from a2kay.core.schema.field import FieldSpec
from a2kay.core.schema.rules import ANCHOR_HINT, PROVENANCE_FIELDS, AnyOf, AtMostOne, Condition, ExactlyOne
from a2kay.core.schema.ui import UiHints

IdType = Literal["number", "slug", "date", "instant", "given"]


_HANDLE_SLOT = re.compile(r"\{n(?::(\d+))?\}")


class IdSpec(Spec, BaseModel):
    """What a kind's id is (ADR 0050). Authored on every kind, never defaulted.

    An id is unique per kind in the vault, and it is the identity: a ref is ``type/id``.
    """

    type: IdType


class NoveltySpec(Spec, BaseModel):
    """How a create of this kind looks for what the vault already holds (ADR 0055).

    ``speaker`` names the link field saying who said or measured it. A create returns the entities of
    the kind that share a speaker, an ``about`` target or the parent, ranked by title (``candidates``),
    and a ``near_duplicate`` warning for one with the same speaker and a near-identical title. The write
    always lands: the server never merges and never refuses on similarity. ``seen`` names the datetime
    field a repetition by the same speaker moves (the agent updates the earlier entity instead).
    """

    speaker: str
    seen: str | None = None


class RouteSpec(Spec, BaseModel):
    """A call the kind's owner vouches for (ADR 0068): the question it answers, the verb and its arguments.

    Data, not a call string, so each surface spells it as it runs it (``find(type="project", …)`` over MCP,
    ``a2kay find --type project …`` at a terminal; see :mod:`a2kay.core.vault.routes`). The loader checks the kinds,
    fields and lifecycle classes it names exist; a contract test runs every one.
    """

    ask: str
    verb: str
    args: dict[str, object] = Field(default_factory=dict)


class HandleSpec(Spec, BaseModel):
    """How people number a kind's entities inside their parent (ADR 0050): ``ADR 0007``.

    The number is minted per parent (the highest under that parent plus one), stored as the
    entity's ``handle`` field and shown through ``format``, which holds ``{n}`` or ``{n:04}``.
    It is a name, never an identity: a link stores ``type/id``, and a move to another parent
    mints the entity a new handle.
    """

    format: str
    scope: Literal["parent"]

    @property
    def slot(self) -> re.Match[str] | None:
        return _HANDLE_SLOT.search(self.format)

    def render(self, n: int) -> str:
        match = self.slot
        if match is None:
            return self.format
        width = int(match[1] or 0)
        return self.format[: match.start()] + str(n).zfill(width) + self.format[match.end() :]

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = handler(self)
        return written


_MACHINE_LABEL = re.compile(r"[SP]\d+|others", re.IGNORECASE)


def is_machine_label(label: str) -> bool:
    return _MACHINE_LABEL.fullmatch(label.strip()) is not None


class EntityType(Spec, BaseModel):
    """Full in-memory shape of an ontology type — and the shape of its ``.yml`` file.

    Declaration order IS the file's key order, so the fields below are ordered for a
    human opening the file: identity, then shape, then what it may contain, then the
    smaller declarations.
    """

    name: str
    id: IdSpec
    handle: HandleSpec | None = None
    root_pattern: str | None = None
    file_pattern: str
    shape: Shape
    body: BodyPolicy | None = None
    fields: tuple[FieldSpec, ...] = ()
    parents: tuple[str, ...] = ()
    on_create_emit: tuple[str, ...] = ()
    conditions: tuple[Condition, ...] = ()
    exactly_one: tuple[ExactlyOne, ...] = ()
    any_of: tuple[AnyOf, ...] = ()
    at_most_one: tuple[AtMostOne, ...] = ()
    anchors: tuple[str, ...] = ()
    unique: tuple[str | tuple[str, ...], ...] = ()
    time: str | tuple[str, ...] | None = None
    sensitivity: Level | None = None
    summary: tuple[str, ...] = ()
    cardinality_per_instance: int | None = None
    validation_overrides: dict[CheckName, Severity] = Field(default_factory=dict)
    novelty: NoveltySpec | None = None
    action_items: str | None = None
    when_to_use: str = ""
    guidance: str = ""
    group: str = ""
    routes: tuple[RouteSpec, ...] = ()
    ui: UiHints | None = None

    @property
    def speaker_fields(self) -> tuple[FieldSpec, ...]:
        return tuple(
            spec
            for spec in self.fields
            if spec.node_kind is not None and any(f.name == "person" and f.link_target == "person" for f in spec.fields or ())
        )

    def unmatched_speakers(self, values: Mapping[str, object]) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for spec in self.speaker_fields:
            items = values.get(spec.name)
            if not isinstance(items, list):
                continue
            rows = [cast("Mapping[str, object]", i) for i in cast("list[object]", items) if isinstance(i, dict)]
            labels = [
                str(row["label"])
                for row in rows
                if row.get("label") and is_empty(row.get("person")) and not is_machine_label(str(row["label"]))
            ]
            if labels:
                out[spec.name] = labels
        return out

    def companion_kinds(self) -> list[str]:
        return list(self.on_create_emit)

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        dumped: dict[str, object] = handler(self)
        held = dumped.get("fields")
        if isinstance(held, list):
            listed: list[object] = held
            dumped["fields"] = [d for d, f in zip(listed, self.fields, strict=True) if not (f.inherited or f.aspects)]
        written: dict[str, object] = prune_dict(dumped)
        return written

    @model_validator(mode="after")
    def _root_pattern_names_no_parent(self) -> EntityType:
        if self.root_pattern is not None and "{parent_path}" in self.root_pattern:
            msg = f"{self.name}: root_pattern places an entity with no parent, so it cannot use {{parent_path}}"
            raise ValueError(msg)
        return self

    @property
    def any_of_rules(self) -> tuple[AnyOf, ...]:
        return (*self.any_of, AnyOf(fields=self.anchors, hint=ANCHOR_HINT)) if self.anchors else self.any_of

    @property
    def at_most_one_rules(self) -> tuple[AtMostOne, ...]:
        pair = tuple(name for name in PROVENANCE_FIELDS if name in self.anchors)
        return (*self.at_most_one, AtMostOne(fields=pair)) if len(pair) == len(PROVENANCE_FIELDS) else self.at_most_one

    @property
    def body_policy(self) -> BodyPolicy:
        return self.body or "optional"

    def body_may_be_empty(self, values: Mapping[str, object]) -> bool:
        return any(rule.body == "optional" and rule.holds(values) for rule in self.conditions)

    @property
    def unique_keys(self) -> tuple[tuple[str, ...], ...]:
        return tuple((u,) if isinstance(u, str) else u for u in self.unique)

    @property
    def unique_labels(self) -> list[str]:
        return [" + ".join(group) for group in self.unique_keys]

    @property
    def time_fields(self) -> tuple[str, ...]:
        if self.time is None:
            return ()
        return (self.time,) if isinstance(self.time, str) else self.time

    def handle_label(self, number: object) -> str | None:
        if self.handle is None or not isinstance(number, int) or isinstance(number, bool):
            return None
        return self.handle.render(number)

    @property
    def placement(self) -> VaultPlacement:
        return VaultPlacement(pattern=self.file_pattern, shape=self.shape, root=self.root_pattern)


class InlineKind(Spec, BaseModel):
    """A kind stored inside its owner's frontmatter, never in a file of its own (ADR 0038).

    A field of another kind declares ``type: list[<name>]``; each item of that field is
    one of these, indexed as a node owned by the entity. ``key`` names the item field
    that titles each item and, when the item has no ``id``, gives it its identity.
    """

    name: str
    storage: Literal["inline"] = "inline"
    key: str
    when_to_use: str = ""
    fields: tuple[FieldSpec, ...] = ()
    time: str | tuple[str, ...] | None = None
    ui: UiHints | None = None

    @property
    def time_fields(self) -> tuple[str, ...]:
        if self.time is None:
            return ()
        return (self.time,) if isinstance(self.time, str) else self.time

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = prune_dict(handler(self))
        return written


class Aspect(Spec, BaseModel):
    """A plugin's fields on another kind's entity, as ``.a2kay/aspects/<plugin>.<aspect>.yml`` declares it.

    ``name`` is the full ``plugin.aspect`` id (``crm.contact``), taken from the file's name; each
    field's name carries the plugin prefix once loaded (``crm.stage``). ``aspect_of`` names the
    kinds it attaches to. Fields only: no body, no statuses of its own (ADR 0042 item 11).
    """

    name: str
    aspect_of: tuple[str, ...] = ()
    guidance: str = ""
    fields: tuple[FieldSpec, ...] = ()

    @property
    def plugin(self) -> str:
        return self.name.partition(".")[0]

    def attaches_to(self, kind: str) -> bool:
        return any(kind == target or kind.endswith(f".{target}") for target in self.aspect_of)

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = prune_dict(handler(self))
        return written
