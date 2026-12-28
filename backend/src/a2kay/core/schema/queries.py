from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from lean_wire import is_empty

from a2kay.core.schema.field_types import type_family
from a2kay.core.typed_errors import UnknownTypeError

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from a2kay.core.schema.kind import EntityType, InlineKind


from a2kay.core.schema.field import FieldSpec


def expand_inline_fields(schema: EntityType, inline_kinds: Mapping[str, InlineKind]) -> tuple[EntityType, list[str]]:
    missing: list[str] = []
    fields: list[FieldSpec] = []
    for f in schema.fields:
        kind = f.node_kind
        if kind is None:
            fields.append(f)
            continue
        inline = inline_kinds.get(kind)
        if inline is None:
            missing.append(kind)
            fields.append(f)
            continue
        fields.append(f.model_copy(update={"fields": inline.fields, "item_key": inline.key}))
    return schema.model_copy(update={"fields": tuple(fields)}), missing


def inherit_fields(schema: EntityType, base: Iterable[FieldSpec]) -> EntityType:
    own = {f.name for f in schema.fields}
    inherited = tuple(f.model_copy(update={"inherited": True}) for f in base if f.name not in own)
    if schema.handle is not None and "handle" not in own:
        inherited = (*inherited, FieldSpec(name="handle", type="int", inherited=True))
    return schema.model_copy(update={"fields": (*schema.fields, *inherited)}) if inherited else schema


def effective_fields(fields: Mapping[str, object], schema: EntityType | None) -> tuple[dict[str, object], list[str]]:
    out = dict(fields)
    defaulted: list[str] = []
    for f in schema.fields if schema is not None else ():
        if f.default is not None and is_empty(out.get(f.name)):
            out[f.name] = f.default
            defaulted.append(f.name)
    return out, defaulted


def children_of(parent: str, schemas: Iterable[EntityType]) -> list[str]:
    return sorted(s.name for s in schemas if parent in s.parents)


@dataclass(frozen=True)
class FieldClash:
    """A field name two kinds declare as different types: the first kind that did, and the one that disagrees."""

    field: str
    kind: str
    type: str
    other_kind: str
    other_type: str

    def describe(self) -> str:
        return (
            f"field_type_clash: '{self.field}' is {self.type} in {self.kind} but {self.other_type} in {self.other_kind}; "
            "a field name has one type across the vault, so rename one of them"
        )


def field_type_clashes(schemas: Iterable[EntityType]) -> list[FieldClash]:
    first: dict[str, tuple[str, str]] = {}
    clashes: list[FieldClash] = []
    for schema in sorted(schemas, key=lambda s: s.name):
        for spec in schema.fields:
            if spec.inherited:
                continue
            seen = first.setdefault(spec.name, (schema.name, spec.type))
            if seen[0] != schema.name and type_family(seen[1]) != type_family(spec.type):
                clashes.append(FieldClash(spec.name, seen[0], seen[1], schema.name, spec.type))
    return clashes


def require_type(schemas: dict[str, EntityType], type_: str) -> EntityType:
    schema = schemas.get(type_)
    if schema is None:
        named = sorted(name for name in schemas if name.endswith(f".{type_}"))
        if len(named) == 1:
            return schemas[named[0]]
        if named:
            msg = f"ambiguous_type: {type_} is {', '.join(named)}; use the full name"
            raise UnknownTypeError(msg, details={"type": type_, "candidates": named, "registered": sorted(schemas)})
        msg = f"unknown_type: {type_}"
        raise UnknownTypeError(
            msg,
            details={"type": type_, "registered": sorted(schemas)},
        )
    return schema
