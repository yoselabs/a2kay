from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, cast

from a2kay.core.ids import id_problem
from a2kay.core.link import Link
from a2kay.core.schema.aspects import plugin_of, removed_keys
from a2kay.core.schema.field_schema import CONTENT_KEYWORDS
from a2kay.core.schema.field_types import type_family, type_token_error
from a2kay.core.schema.lists import ITEM_KIND, LIST_KIND, item_field_declarations, item_field_specs
from a2kay.core.writes.field_patch import member_label, same_member
from a2kay.services.findings import Finding
from a2kay.services.ontology_store import base_fields

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

    from jsonschema.protocols import Validator, _JsonParameter

    from a2kay.core.entity import Entity
    from a2kay.core.schema import CheckName, EntityType, FieldSpec


def check_relation_as_field(schema: EntityType, frontmatter: dict[str, object], child_kinds: Collection[str]) -> list[Finding]:
    fields = {f.name for f in schema.fields}
    return [
        Finding("relation_as_field", f"{kind}: a {kind} is stored as a file in this entity's folder, not as a field", field=kind)
        for kind in child_kinds
        if kind in frontmatter and kind not in fields
    ]


def valid_names(schema: EntityType, key: str) -> list[str]:
    aspect = [f.name for f in schema.fields if f.aspects]
    plugin = plugin_of(key)
    if plugin is not None:
        return [n for n in aspect if n.startswith(f"{plugin}.")] or aspect
    return [*(f.name for f in schema.fields if not f.inherited and not f.aspects), *aspect]


def _taken_by(key: str, kinds: Collection[EntityType]) -> str:
    names = sorted(k.name for k in kinds if any(f.name == key and not f.inherited for f in k.fields))
    return f"; kinds that take {key}: {', '.join(names)}" if names else ""


def check_undeclared_fields(
    schema: EntityType,
    frontmatter: dict[str, object],
    child_kinds: Collection[str],
    installed: Collection[str] | None = None,
    kinds: Collection[EntityType] = (),
) -> list[Finding]:
    known = {f.name for f in (*schema.fields, *base_fields())} | set(child_kinds)
    kept = set(removed_keys(frontmatter, installed)) if installed is not None else set()
    return [
        Finding(
            "undeclared_field",
            f"{key}: {schema.name} declares no such field — declare it in the kind or leave it out{_taken_by(key, kinds)}",
            field=key,
            facts={"allowed": valid_names(schema, key)},
        )
        for key in frontmatter
        if key not in known and key not in kept
    ]


def normalize_for_jsonschema(value: object) -> object:
    if isinstance(value, dt.datetime | dt.date):
        return value.isoformat()
    if isinstance(value, Link):
        return value.anchor
    if isinstance(value, list):
        return [normalize_for_jsonschema(v) for v in cast("Sequence[object]", value)]
    if isinstance(value, dict):
        return {k: normalize_for_jsonschema(v) for k, v in cast("Mapping[str, object]", value).items()}
    return value


def jsonschema_instance(values: Mapping[str, object]) -> Mapping[str, _JsonParameter]:
    return cast("Mapping[str, _JsonParameter]", {k: normalize_for_jsonschema(v) for k, v in values.items()})


def check_fields(validator: Validator, schema: EntityType, frontmatter: dict[str, object]) -> list[Finding]:
    normalized = jsonschema_instance(frontmatter)
    required = {f.name for f in schema.fields if f.required}
    missing: list[str] = []
    out: list[Finding] = []
    for err in validator.iter_errors(normalized):
        if err.validator == "required" and not err.path:
            missing.extend(name for name in cast("list[str]", err.validator_value) if name not in normalized)
            continue
        field_name = str(err.path[0]) if err.path else "<frontmatter>"
        about = str(err.path[0]) if err.path else None
        empty = err.validator in CONTENT_KEYWORDS or (err.validator == "type" and err.instance is None)
        if len(err.path) == 1 and field_name in required and empty:
            missing.append(field_name)
            continue
        if err.validator == "maxLength" and len(err.path) == 1:
            limit = cast("int", err.validator_value)
            size = len(str(err.instance))
            out.append(
                Finding(
                    "too_long",
                    f"{field_name}: {size} characters, at most {limit} allowed; shorten it",
                    field=about,
                    facts={"max_length": limit, "length": size},
                )
            )
            continue
        if err.validator == "enum" and len(err.path) == 1:
            allowed = ", ".join(str(v) for v in cast("list[object]", err.validator_value))
            check: CheckName = "invalid_status" if field_name == "status" else "invalid_value"
            facts = {"allowed": list(cast("list[object]", err.validator_value))}
            out.append(Finding(check, f"{field_name}:{err.instance!r} is not one of {allowed}", field=about, facts=facts))
            continue
        out.append(Finding("type_coerce", f"{field_name}:{err.message}", field=about))
    hints = {f.name: f.hint for f in schema.fields if f.hint}
    found = [
        Finding("required_field", f"missing:{name} — {hints[name]}" if name in hints else f"missing:{name}", field=name)
        for name in dict.fromkeys(missing)
    ]
    return [*found, *out]


def check_one_of(schema: EntityType, frontmatter: Mapping[str, object]) -> list[Finding]:
    findings: list[Finding] = []
    for spec in schema.fields:
        if spec.one_of is None or frontmatter.get(spec.name) is None:
            continue
        options = frontmatter.get(spec.one_of)
        if isinstance(options, list) and options and frontmatter[spec.name] not in options:
            reason = f"{spec.name}:{frontmatter[spec.name]!r} is not one of {spec.one_of} {list(options)}"
            findings.append(Finding("not_an_option", reason, field=spec.name))
    return findings


def check_set_members(specs: Sequence[FieldSpec], values: Mapping[str, object], kinds: Collection[str], path: str = "") -> list[Finding]:
    out: list[Finding] = []
    for spec in specs:
        raw = values.get(spec.name)
        where = f"{path}{spec.name}"
        if spec.is_set and isinstance(raw, list):
            items = cast("list[object]", raw)
            seen: set[str] = set()
            for i, item in enumerate(items):
                label = member_label(item, spec, kinds)
                if label not in seen and any(same_member(prior, item, spec, kinds) for prior in items[:i]):
                    seen.add(label)
                    reason = f"{where}:{label!r} is in the set twice"
                    out.append(Finding("duplicate_member", reason, field=where, facts={"member": label}))
        if not spec.fields:
            continue
        if isinstance(raw, dict):
            out.extend(check_set_members(spec.fields, cast("Mapping[str, object]", raw), kinds, f"{where}."))
        elif spec.node_kind is not None and isinstance(raw, list):
            for i, item in enumerate(cast("list[object]", raw)):
                if isinstance(item, dict):
                    out.extend(check_set_members(spec.fields, cast("Mapping[str, object]", item), kinds, f"{where}.{i}."))
    return out


_NOT_A_DECIDER = frozenset({"owner", "session"})


def check_decider(kind: str, fields: Mapping[str, object]) -> list[Finding]:
    value = fields.get("decided_by") if kind == "decision" else None
    if not isinstance(value, str) or value.strip("[] ").lower() not in _NOT_A_DECIDER:
        return []
    reason = f"decided_by: '{value}' is not a person — link the person who decided, or file an option or a question until someone decides"
    return [Finding("invalid_value", reason, field="decided_by")]


def check_id(schema: EntityType, id_: str) -> list[Finding]:
    problem = id_problem(schema, id_) if id_ else None
    return [Finding("invalid_id", problem, field="id", facts={"id_type": schema.id.type})] if problem else []


def item_list(schema: EntityType, parent: Entity | None) -> Entity | None:
    return parent if schema.name == ITEM_KIND and parent is not None and parent.type == LIST_KIND else None


def with_item_fields(schema: EntityType, parent: Entity | None) -> EntityType:
    if schema.name != ITEM_KIND or parent is None or parent.type != LIST_KIND:
        return schema
    return schema.model_copy(update={"fields": (*schema.fields, *item_field_specs(parent.fields))})


def check_item_fields(schemas: Iterable[EntityType], frontmatter: Mapping[str, object]) -> list[Finding]:
    typed: dict[str, tuple[str, str]] = {}
    for schema in sorted(schemas, key=lambda s: s.name):
        for spec in schema.fields:
            typed.setdefault(spec.name, (schema.name, spec.type))
    out: list[Finding] = []
    for declared in item_field_declarations(frontmatter):
        name, type_ = str(declared["name"]), str(declared["type"])
        problem = type_token_error(type_)
        if problem is not None:
            out.append(Finding("invalid_value", f"item_fields: {name}: {problem}", field="item_fields"))
            continue
        held = typed.get(name)
        if held is not None and type_family(held[1]) != type_family(type_):
            reason = (
                f"item_fields: {name} is {type_} here but {held[1]} in {held[0]}; "
                "a field name has one type across the vault, so name it differently"
            )
            out.append(Finding("field_type_clash", reason, field="item_fields", facts={"name": name, "kind": held[0], "type": held[1]}))
    return out
