"""A batch create, planned (ADR 0061): the call's own type, parent, fields and attach merged into each item, ``$name`` back-references
found, an order in which every item comes after the items it names.

Nothing here reads the vault: :func:`plan` turns what an agent sent into one :class:`Step` per
item (its create arguments, the names it needs, or the refusal it already earned), and
:func:`order` sorts them. :func:`bind` puts the refs of the items written so far in place of
their ``$names``. The router runs the steps in one write scope, so the batch is one commit.

A call-wide fault (no items, too many, a ``ref_as`` twice, a default no item's kind declares)
refuses the whole call before anything is written; anything about one item refuses that item.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from a2kay.core.typed_errors import A2KayError, DependencyFailedError, InvalidArgumentError
from a2kay.wire.models import Attach

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

#: The most items one call takes: the batch holds the vault's write lock while it runs.
MAX_ITEMS = 100

_NAME = r"[A-Za-z_][A-Za-z0-9_-]*"
_WHOLE = re.compile(rf"\$({_NAME})")
_WIKILINK = re.compile(rf"\[\[\$({_NAME})([|#][^\]]*)?\]\]")
_REF_AS = re.compile(_NAME)


class _Item(BaseModel):
    """One item as the wire sends it: a single create's arguments but ``body_file``, and ``ref_as``."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    type_: str | None = Field(default=None, alias="type")
    title: str
    id_: str | None = Field(default=None, alias="id")
    parent: str | None = None
    fields: dict[str, Any] | None = None
    body: str | None = None
    attach: Attach | str | None = None
    transcript: str | None = None
    ref_as: str | None = None


class _Defaults(BaseModel):
    """What every item takes unless it says otherwise."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    type_: str | None = Field(default=None, alias="type")
    parent: str | None = None
    fields: dict[str, Any] | None = None
    attach: Attach | str | None = None


@dataclass(frozen=True)
class Step:
    """One item, planned: the create arguments with ``$names`` still in them, the names it
    needs, the name it is given, or the refusal it earned before anything ran."""

    index: int
    ref_as: str | None = None
    create: dict[str, Any] = field(default_factory=dict[str, Any])
    needs: tuple[str, ...] = ()
    refusal: A2KayError | None = None


def plan(items: Sequence[object], defaults: Mapping[str, Any] | None, declared: Callable[[str], frozenset[str] | None]) -> list[Step]:
    """Each item's :class:`Step`; ``declared(kind)`` names the fields a kind takes (``None`` for no
    such kind), and a default field is applied only to the items whose kind takes it."""
    if not items or len(items) > MAX_ITEMS:
        msg = f"invalid_argument: items takes 1 to {MAX_ITEMS} entities; send more in further calls"
        raise InvalidArgumentError(msg, details={"argument": "items", "value": len(items)})
    shared = _defaults(defaults)
    named = _names(items)
    steps = [_step(i, raw, shared, named, declared) for i, raw in enumerate(items)]
    _refuse_unused_defaults(shared, steps, declared)
    return steps


def order(steps: Sequence[Step]) -> tuple[list[int], dict[int, A2KayError]]:
    """The indexes in an order where each item follows every item it names, earliest first
    where there is a choice; and the refusal of each item caught in a loop of names."""
    by_name = {s.ref_as: s.index for s in steps if s.ref_as is not None}
    waiting = {s.index: {by_name[n] for n in s.needs if n in by_name} for s in steps}
    done: list[int] = []
    while ready := [i for i, needs in sorted(waiting.items()) if not needs]:
        for i in ready:
            done.append(i)
            del waiting[i]
        for needs in waiting.values():
            needs.difference_update(ready)
    looped: dict[int, A2KayError] = {}
    for i in sorted(waiting):
        names = [n for n in steps[i].needs if by_name.get(n) in waiting]
        msg = (
            f"dependency_failed: items[{i}] and the items it names through {', '.join(f'${n}' for n in names)} name each other, "
            "so none can be written first"
        )
        hint = "create them without one of those links, then add it with update"
        looped[i] = DependencyFailedError(msg, hint=hint, details={"item": i, "needs": names})
    return done, looped


def bind(value: Any, refs: Mapping[str, str]) -> Any:
    """``value`` with each ``$name`` (a whole string, or a ``[[$name]]`` link) as the ref it names."""
    if isinstance(value, str):
        whole = _WHOLE.fullmatch(value)
        if whole is not None:
            return refs[whole.group(1)]
        return _WIKILINK.sub(lambda m: f"[[{refs[m.group(1)]}{m.group(2) or ''}]]", value)
    if isinstance(value, list):
        return [bind(v, refs) for v in cast("list[Any]", value)]
    if isinstance(value, dict):
        return {k: bind(v, refs) for k, v in cast("dict[str, Any]", value).items()}
    return value


def _names_in(value: Any) -> list[str]:
    """Every ``$name`` ``value`` refers to, in order."""
    if isinstance(value, str):
        whole = _WHOLE.fullmatch(value)
        return [whole.group(1)] if whole is not None else [m.group(1) for m in _WIKILINK.finditer(value)]
    if isinstance(value, list):
        return [n for v in cast("list[Any]", value) for n in _names_in(v)]
    if isinstance(value, dict):
        return [n for v in cast("dict[str, Any]", value).values() for n in _names_in(v)]
    return []


def _defaults(defaults: Mapping[str, Any] | None) -> _Defaults:
    try:
        return _Defaults.model_validate(defaults or {})
    except ValidationError as exc:
        refusal = _invalid("create", exc)
        raise refusal from exc


def _names(items: Sequence[object]) -> set[str]:
    """Each item's ``ref_as``; a malformed or repeated one refuses the call, since every item
    that names it would be ambiguous."""
    seen: set[str] = set()
    for i, raw in enumerate(items):
        name = cast("Mapping[str, Any]", raw).get("ref_as") if isinstance(raw, Mapping) else None
        if name is None:
            continue
        if not isinstance(name, str) or not _REF_AS.fullmatch(name):
            msg = f"invalid_argument: items[{i}].ref_as {name!r} is not a name: a letter or _, then letters, digits, _ or -"
            raise InvalidArgumentError(msg, details={"argument": f"items[{i}].ref_as", "value": name})
        if name in seen:
            msg = f"invalid_argument: two items are given ref_as {name!r}; each name is one item's"
            raise InvalidArgumentError(msg, details={"argument": f"items[{i}].ref_as", "value": name})
        seen.add(name)
    return seen


def _step(index: int, raw: object, shared: _Defaults, named: set[str], declared: Callable[[str], frozenset[str] | None]) -> Step:
    try:
        item = _Item.model_validate(raw)
    except ValidationError as exc:
        return Step(index=index, refusal=_invalid(f"items[{index}]", exc))
    kind = item.type_ or shared.type_
    if kind is None:
        msg = f"invalid_argument: items[{index}] has no type, and the call names none"
        return Step(index=index, ref_as=item.ref_as, refusal=InvalidArgumentError(msg, details={"argument": f"items[{index}].type"}))
    takes = declared(kind) or frozenset()
    # A default that names the item itself is for the others: a parent's children, a source's claims.
    mine = {item.ref_as} if item.ref_as is not None else set()
    fields = {k: v for k, v in (shared.fields or {}).items() if k in takes and not mine & set(_names_in(v))}
    for key, value in (item.fields or {}).items():
        if value is None:
            fields.pop(key, None)
        else:
            fields[key] = value
    parent = item.parent if "parent" in item.model_fields_set else shared.parent
    if mine & set(_names_in(parent)) and "parent" not in item.model_fields_set:
        parent = None
    attach = item.attach if "attach" in item.model_fields_set else shared.attach
    create: dict[str, Any] = {
        "type_": kind,
        "title": item.title,
        "id_": item.id_,
        "parent": parent,
        "fields": fields,
        "body": item.body,
        "attach": attach,
        "transcript": item.transcript,
    }
    needs = tuple(dict.fromkeys(_names_in([parent, fields, item.body])))
    unknown = [n for n in needs if n not in named]
    if unknown:
        listed = ", ".join(f"${n}" for n in unknown)
        msg = f"invalid_argument: items[{index}] names {listed}, which no item is given as its ref_as"
        hint = "give the item it means ref_as, or write its ref (type/id)"
        refusal = InvalidArgumentError(msg, hint=hint, details={"argument": f"items[{index}]", "value": unknown})
        return Step(index=index, ref_as=item.ref_as, refusal=refusal)
    return Step(index=index, ref_as=item.ref_as, create=create, needs=needs)


def _refuse_unused_defaults(shared: _Defaults, steps: Sequence[Step], declared: Callable[[str], frozenset[str] | None]) -> None:
    """A default field no item's kind takes is a typo or a wrong kind: dropping it silently would
    file every item without it. Not judged while an item's kind is unknown (that item is refused)."""
    takes = [declared(str(s.create["type_"])) for s in steps if s.create]
    if not takes or any(t is None for t in takes):
        return
    taken = frozenset[str]().union(*(t for t in takes if t is not None))
    unused = sorted(set(shared.fields or {}) - taken)
    if unused:
        msg = f"invalid_argument: no item's kind takes the shared field(s) {', '.join(unused)}"
        hint = "see intro(kind=…) for each kind's fields"
        raise InvalidArgumentError(msg, hint=hint, details={"argument": "fields", "value": unused})


def _invalid(argument: str, exc: ValidationError) -> InvalidArgumentError:
    """A pydantic failure as the one ``invalid_argument`` an agent can act on."""
    first = exc.errors()[0]
    # A union of models adds the member's class name to the location (`attach.Attach.local_file`); a field is never capitalised.
    where = ".".join(str(p) for p in first["loc"] if not (isinstance(p, str) and p[:1].isupper()))
    at = f"{argument}.{where}" if where else argument
    reason = "is not an argument an item takes" if first["type"] == "extra_forbidden" else first["msg"].lower()
    msg = f"invalid_argument: {at} {reason}"
    return InvalidArgumentError(msg, details={"argument": at})


__all__ = ["MAX_ITEMS", "Step", "bind", "order", "plan"]
