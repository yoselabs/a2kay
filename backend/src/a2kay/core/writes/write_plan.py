"""What an entity write sends, decided from what it was given and what is held (the plan layer).

Pure: each function takes the kind, the fields held and the fields sent, and returns what
the write sends, or refuses. The verbs in :mod:`a2kay.routers.entity` resolve links over
the plan, validate it, and hand it to the store; nothing here reads the store or the graph.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from a2kay.core.entity import format_timestamp
from a2kay.core.schema import effective_fields
from a2kay.core.schema.coerce import str_seq
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import resolution_key
from a2kay.core.writes.field_patch import member_label, same_member

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence
    from datetime import datetime

    from a2kay.core.schema import EntityType, FieldSpec

#: What a field the file does not hold compares as: never equal to a value sent.
_ABSENT = object()


@dataclass(frozen=True)
class UpdatePlan:
    """What an update sends: ``sent`` is resolved and written, ``changed`` (the values that
    differ from the file's, nulls left out) is what its fields are checked over."""

    sent: dict[str, object]
    changed: dict[str, object]


def create_fields(schema: EntityType, title: str, given: Mapping[str, object], *, now: datetime) -> dict[str, object]:
    """The fields a create sends: the title, what was given, and ``arrived_at`` for a kind
    that has one and was not given it."""
    sent = {"title": title, **given}
    if any(f.name == "arrived_at" for f in schema.fields) and "arrived_at" not in given:
        # An inbox item arrives when it is created: without it new inbox items sorted by
        # `created` and migrated ones by `arrived_at` (mcp-feedback r3 W9).
        sent["arrived_at"] = format_timestamp(now)
    return sent


def plan_update(
    schema: EntityType,
    held: Mapping[str, object],
    given: Mapping[str, object],
    kinds: Collection[str],
    *,
    linked_names: Collection[str] = (),
) -> UpdatePlan:
    """What an update sends, from ``given`` over the ``held`` fields.

    A defaulted field sent back with its default is dropped, a set sent back as held is
    dropped (any other set in ``fields`` is refused), and a rename keeps the old title in
    ``aliases`` when a ``[[link]]`` binds by it: ``linked_names`` are the resolution keys
    the entity's wikilink backlinks are written with.
    """
    sent = without_unchanged_defaults(schema, held, dict(given))
    sent = refuse_sets_in_fields(schema.fields, held, sent, kinds)
    sent = keep_old_title(held, sent, linked_names)
    # A value sent back as the file already holds it is no new value: a read sent
    # back whole writes, whatever an older file held. A null only removes.
    changed = {k: v for k, v in sent.items() if held.get(k, _ABSENT) != v}
    return UpdatePlan(sent=sent, changed=without_nulls(changed))


def without_unchanged_defaults(schema: EntityType, held: Mapping[str, object], fields: dict[str, object]) -> dict[str, object]:
    """Drop a defaulted field sent back with its default value (04 §4.4).

    A read fills in the defaults the file leaves out, so an agent that edits one field
    and sends the fields back sends those too. Unchanged, they are no write — the
    effective value is the same either way — and the read sent back stays a no-op.
    """
    if not fields:
        return fields
    effective, defaulted = effective_fields(held, schema)
    same = {name for name in defaulted if name in fields and fields[name] == effective[name]}
    return {k: v for k, v in fields.items() if k not in same} if same else fields


def refuse_sets_in_fields(
    specs: Sequence[FieldSpec], held: Mapping[str, object], sent: Mapping[str, object], kinds: Collection[str], path: str = ""
) -> dict[str, object]:
    """``sent`` without each set sent back exactly as ``held`` holds it; any other value for a
    set, at any depth, is refused: `fields` never replaces a set (fields-sets)."""
    out = dict(sent)
    for name, value in sent.items():
        spec = next((s for s in specs if s.name == name), None)
        if spec is None or value is None:
            continue
        where = f"{path}{name}"
        stored = held.get(name)
        if spec.is_set:
            if _same_set(stored, value, spec, kinds):
                del out[name]
                continue
            msg = f"invalid_argument: {where} is a set: `fields` would replace its members"
            raise InvalidArgumentError(
                msg,
                hint=(
                    f'add members with add={{"{name}": [...]}}, drop them with remove={{"{name}": [...]}}; '
                    f'to swap the whole set send it in fields with replace=["{name}"]'
                ),
                details={"argument": "fields", "field": where},
            )
        if spec.type == "object" and spec.fields and isinstance(value, Mapping):
            inner = cast("Mapping[str, object]", stored) if isinstance(stored, Mapping) else {}
            kept = refuse_sets_in_fields(spec.fields, inner, cast("Mapping[str, object]", value), kinds, path=f"{where}.")
            if kept:
                out[name] = kept
            else:
                del out[name]
    return out


def keep_old_title(held: Mapping[str, object], sent: dict[str, object], linked_names: Collection[str]) -> dict[str, object]:
    """``sent`` with the old title added to ``aliases`` when the update renames an entity
    that a ``[[Old Title]]`` links to, so that link still binds: a rename never breaks one."""
    old = held.get("title")
    new = sent.get("title")
    if not isinstance(old, str) or not isinstance(new, str) or resolution_key(old) == resolution_key(new):
        return sent
    key = resolution_key(old)
    if key not in linked_names:
        return sent
    aliases = list(str_seq(sent.get("aliases", held.get("aliases"))))
    if any(resolution_key(a) == key for a in aliases):
        return sent
    return {**sent, "aliases": [*aliases, old]}


def without_nulls(fields: Mapping[str, object]) -> dict[str, object]:
    """``fields`` with every ``None`` dropped, at every depth: a null removes, it is no value to check."""
    return {k: without_nulls(cast("Mapping[str, object]", v)) if isinstance(v, Mapping) else v for k, v in fields.items() if v is not None}


def members(
    specs: Sequence[FieldSpec], fields: Mapping[str, object], doc: Mapping[str, object], kinds: Collection[str], path: str = ""
) -> dict[str, list[str]]:
    """Each set ``doc`` names, by dotted path, with its members in ``fields``."""
    out: dict[str, list[str]] = {}
    for name, value in doc.items():
        spec = next((s for s in specs if s.name == name), None)
        if spec is None:
            continue
        held = fields.get(name)
        if spec.is_set:
            items: list[object] = cast("list[object]", held) if isinstance(held, list) else []
            out[f"{path}{name}"] = [member_label(m, spec, kinds) for m in items]
        elif isinstance(value, Mapping):
            inner = cast("Mapping[str, object]", held) if isinstance(held, Mapping) else {}
            out.update(members(spec.fields or (), inner, cast("Mapping[str, object]", value), kinds, path=f"{path}{name}."))
    return out


def own_keys(type_: str, id_: str | None, fields: Mapping[str, object]) -> frozenset[str]:
    """The resolution keys an entity being written answers to: a link in its own body to
    itself binds before the write indexes it."""
    names = [fields.get("title"), *str_seq(fields.get("aliases")), *((id_, f"{type_}/{id_}") if id_ else ())]
    return frozenset(resolution_key(str(n)) for n in names if n)


def _same_set(stored: object, sent: object, spec: FieldSpec, kinds: Collection[str]) -> bool:
    held: list[object] = cast("list[object]", stored) if isinstance(stored, list) else []
    given: list[object] | None = cast("list[object]", sent) if isinstance(sent, list) else None
    if given is None or len(held) != len(given):
        return False
    return all(any(same_member(h, g, spec, kinds) for h in held) for g in given)


__all__ = [
    "UpdatePlan",
    "create_fields",
    "keep_old_title",
    "members",
    "own_keys",
    "plan_update",
    "refuse_sets_in_fields",
    "without_nulls",
    "without_unchanged_defaults",
]
