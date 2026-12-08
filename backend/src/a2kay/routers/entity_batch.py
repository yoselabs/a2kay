"""A batch create, planned (ADR 0061): the call's own type, parent, fields and attach merged into each item, ``$name`` back-references
found, an order in which every item comes after the items it names.

Nothing here reads the vault: :func:`plan` turns what an agent sent into one :class:`Step` per
item (its create arguments, the names it needs, or the refusal it already earned), and
:func:`order` sorts them. :func:`bind` puts the refs of the items written so far in place of
their ``$names``. The router runs the steps in one write scope, so the batch is one commit.

A call-wide fault (no items, too many, a ``ref_as`` twice, a default no item's kind declares)
refuses the whole call before anything is written; anything about one item refuses that item.

An ``update`` or ``delete`` batch (ADR 0070) is simpler: no ``$name``, no order. :func:`plan_each` merges
the call's own values into each item (the item wins) and validates the result as one single call's arguments.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from a2kay.core.typed_errors import A2KayError, DependencyFailedError, InvalidArgumentError
from a2kay.routers.entity_args import split_title
from a2kay.wire.models import SENSITIVE_SHAPE, Attach, BodyEdit, BodyFile

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

#: The most items one call takes: the batch holds the vault's write lock while it runs.
MAX_ITEMS = 100

_NAME = r"[A-Za-z_][A-Za-z0-9_-]*"
_WHOLE = re.compile(rf"\$({_NAME})")
_WIKILINK = re.compile(rf"\[\[\$({_NAME})([|#][^\]]*)?\]\]")
_REF_AS = re.compile(_NAME)
_BODY_LINK = re.compile(r"\[\[([^\]|#]+)")


class _Item(BaseModel):
    """One item as the wire sends it: a single create's arguments, and ``ref_as``."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    type_: str | None = Field(default=None, alias="type")
    title: str | None = None
    id_: str | None = Field(default=None, alias="id")
    parent: str | None = None
    fields: dict[str, object] | None = None
    body: str | None = None
    attach: Attach | str | None = None
    body_file: BodyFile | str | None = None
    transcript: str | None = None
    ref_as: str | None = None


class _Defaults(BaseModel):
    """What every item takes unless it says otherwise."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    type_: str | None = Field(default=None, alias="type")
    parent: str | None = None
    fields: dict[str, object] | None = None
    attach: Attach | str | None = None


class _UpdateItem(BaseModel):
    """One ``update`` item as the wire sends it: a single update's arguments."""

    model_config = ConfigDict(extra="forbid")

    ref: str | None = None
    version: str | None = None
    title: str | None = None
    parent: str | None = None
    fields: dict[str, object] | None = None
    add: dict[str, object] | None = None
    remove: dict[str, object] | None = None
    replace: list[str] | None = None
    body: str | None = None
    edits: list[BodyEdit] | None = None
    force: bool = False
    attach: Attach | str | None = None
    body_file: BodyFile | str | None = None
    transcript: str | None = None


class _DeleteItem(BaseModel):
    """One ``delete`` item as the wire sends it."""

    model_config = ConfigDict(extra="forbid")

    ref: str | None = None
    version: str | None = None
    force: bool = False
    replace_with: str | None = None


@dataclass(frozen=True)
class Each:
    """One ``update`` or ``delete`` item, planned: the call's arguments, or the refusal it earned."""

    index: int
    args: dict[str, object] = field(default_factory=dict[str, object])
    refusal: A2KayError | None = None


@dataclass(frozen=True)
class Step:
    """One item, planned: the create arguments with ``$names`` still in them, the names it
    needs, the name it is given, or the refusal it earned before anything ran."""

    index: int
    ref_as: str | None = None
    create: dict[str, object] = field(default_factory=dict[str, object])
    needs: tuple[str, ...] = ()
    #: The items of the same call whose explicit ``type/id`` this item's body links: written first (a2kay-ba8o.37).
    after: tuple[int, ...] = ()
    refusal: A2KayError | None = None


def plan(items: Sequence[object], defaults: Mapping[str, object] | None, declared: Callable[[str], frozenset[str] | None]) -> list[Step]:
    """Each item's :class:`Step`; ``declared(kind)`` names the fields a kind takes (``None`` for no
    such kind), and a default field is applied only to the items whose kind takes it."""
    if not items or len(items) > MAX_ITEMS:
        msg = f"invalid_argument: items takes 1 to {MAX_ITEMS} entities; send more in further calls"
        raise InvalidArgumentError(msg, details={"argument": "items", "value": len(items)})
    shared = _defaults(defaults)
    named = _names(items)
    steps = [_step(i, raw, shared, named, declared) for i, raw in enumerate(items)]
    _refuse_unused_defaults(shared, steps, declared)
    return _after_linked(steps)


def _after_linked(steps: list[Step]) -> list[Step]:
    """Each step with ``after`` set: a body link ``[[type/id]]`` to another item's explicit id waits for that item, so the
    link resolves. Only the body: a parent or a link field naming an item not written yet waits on its own."""
    ids = {f"{s.create['type_']}/{s.create['id_']}".lower(): s.index for s in steps if s.create and s.create.get("id_")}
    out: list[Step] = []
    for s in steps:
        body = str(s.create.get("body") or "")
        linked = {ids[k] for k in (str(m.group(1)).strip().lower() for m in _BODY_LINK.finditer(body)) if k in ids}
        linked.discard(s.index)
        out.append(replace(s, after=tuple(sorted(linked))) if linked else s)
    return out


def plan_each(verb: Literal["update", "delete"], items: Sequence[object], defaults: Mapping[str, object]) -> list[Each]:
    """Each item's :class:`Each`: ``defaults`` (the call's values beside ``items``) under the item's own.
    A call-wide fault (no items, too many, a ``ref`` or ``version`` beside them, a default no item takes) refuses the call."""
    if not items or len(items) > MAX_ITEMS:
        msg = f"invalid_argument: items takes 1 to {MAX_ITEMS} entries; send more in further calls"
        raise InvalidArgumentError(msg, details={"argument": "items", "value": len(items)})
    for name, why in (("ref", "send one `ref`, or `items` each with its own"), ("version", "each item carries its own `version`")):
        if name in defaults:
            msg = f"invalid_argument: {name} beside items: {why}"
            raise InvalidArgumentError(msg, details={"argument": name})
    model = _UpdateItem if verb == "update" else _DeleteItem
    try:
        model.model_validate(defaults)
    except ValidationError as exc:
        refusal = invalid("", exc, model)
        raise refusal from exc
    return [_each(i, raw, defaults, model) for i, raw in enumerate(items)]


def _each(index: int, raw: object, shared: Mapping[str, object], model: type[_UpdateItem | _DeleteItem]) -> Each:
    if not isinstance(raw, Mapping):
        return Each(index, refusal=InvalidArgumentError(f"invalid_argument: items[{index}] is not an object"))
    try:
        item = model.model_validate({**shared, **cast("Mapping[str, object]", raw)})
    except ValidationError as exc:
        return Each(index, refusal=invalid(f"items[{index}]", exc, model))
    if item.ref is None:
        msg = f"invalid_argument: items[{index}] has no ref"
        return Each(index, refusal=InvalidArgumentError(msg, details={"argument": f"items[{index}].ref"}))
    return Each(index, args={name: getattr(item, name) for name in item.model_fields_set})


def order(steps: Sequence[Step]) -> tuple[list[int], dict[int, A2KayError]]:
    """The indexes in an order where each item follows every item it names, earliest first
    where there is a choice; and the refusal of each item caught in a loop of names."""
    by_name = {s.ref_as: s.index for s in steps if s.ref_as is not None}
    waiting = {s.index: {by_name[n] for n in s.needs if n in by_name} | set(s.after) for s in steps}
    done: list[int] = []
    while ready := [i for i, needs in sorted(waiting.items()) if not needs]:
        for i in ready:
            done.append(i)
            del waiting[i]
        for needs in waiting.values():
            needs.difference_update(ready)
    looped: dict[int, A2KayError] = {}
    for i in sorted(waiting):
        names = [f"${n}" for n in steps[i].needs if by_name.get(n) in waiting] + [f"items[{j}]" for j in steps[i].after if j in waiting]
        msg = (
            f"dependency_failed: items[{i}] and the items it names through {', '.join(names)} name each other, so none can be written first"
        )
        hint = "create them without one of those links, then add it with update"
        looped[i] = DependencyFailedError(msg, hint=hint, details={"item": i, "needs": names})
    return done, looped


def bind[T](value: T, refs: Mapping[str, str]) -> T:
    """``value`` with each ``$name`` (a whole string, or a ``[[$name]]`` link) as the ref it names: the same shape, so
    a string stays a string, a list a list and a mapping a mapping."""
    return cast("T", _bind(value, refs))


def _bind(value: object, refs: Mapping[str, str]) -> object:
    if isinstance(value, str):
        whole = _WHOLE.fullmatch(value)
        if whole is not None:
            return refs[whole.group(1)]
        return _WIKILINK.sub(lambda m: f"[[{refs[m.group(1)]}{m.group(2) or ''}]]", value)
    if isinstance(value, list):
        return [_bind(v, refs) for v in cast("list[object]", value)]
    if isinstance(value, dict):
        return {k: _bind(v, refs) for k, v in cast("dict[str, object]", value).items()}
    return value


def without_names(fields: Mapping[str, object], names: Sequence[str]) -> dict[str, object]:
    """``fields`` less each field whose value names one of ``names`` as ``$name``."""
    return {k: v for k, v in fields.items() if not set(names) & set(_names_in(v))}


def _names_in(value: object) -> list[str]:
    """Every ``$name`` ``value`` refers to, in order."""
    if isinstance(value, str):
        whole = _WHOLE.fullmatch(value)
        return [whole.group(1)] if whole is not None else [m.group(1) for m in _WIKILINK.finditer(value)]
    if isinstance(value, list):
        return [n for v in cast("list[object]", value) for n in _names_in(v)]
    if isinstance(value, dict):
        return [n for v in cast("dict[str, object]", value).values() for n in _names_in(v)]
    return []


def _defaults(defaults: Mapping[str, object] | None) -> _Defaults:
    try:
        return _Defaults.model_validate(defaults or {})
    except ValidationError as exc:
        refusal = invalid("create", exc)
        raise refusal from exc


def _names(items: Sequence[object]) -> set[str]:
    """Each item's ``ref_as``; a malformed or repeated one refuses the call, since every item
    that names it would be ambiguous."""
    seen: set[str] = set()
    for i, raw in enumerate(items):
        name = cast("Mapping[str, object]", raw).get("ref_as") if isinstance(raw, Mapping) else None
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
        return Step(index=index, refusal=invalid(f"items[{index}]", exc, _Item, FIELDS_ADVICE))
    try:
        title, own = split_title(item.title, item.fields)
    except InvalidArgumentError as exc:
        return Step(index=index, ref_as=item.ref_as, refusal=exc)
    if title is None:
        msg = f"invalid_argument: items[{index}].title field required"
        return Step(index=index, ref_as=item.ref_as, refusal=InvalidArgumentError(msg, details={"argument": f"items[{index}].title"}))
    kind = item.type_ or shared.type_
    if kind is None:
        msg = f"invalid_argument: items[{index}] has no type, and the call names none"
        return Step(index=index, ref_as=item.ref_as, refusal=InvalidArgumentError(msg, details={"argument": f"items[{index}].type"}))
    takes = declared(kind) or frozenset()
    # A default that names the item itself is for the others: a parent's children, a source's claims.
    mine = {item.ref_as} if item.ref_as is not None else set()
    fields = {k: v for k, v in (shared.fields or {}).items() if k in takes and not mine & set(_names_in(v))}
    for key, value in (own or {}).items():
        if value is None:
            fields.pop(key, None)
        else:
            fields[key] = value
    parent = item.parent if "parent" in item.model_fields_set else shared.parent
    if mine & set(_names_in(parent)) and "parent" not in item.model_fields_set:
        parent = None
    attach = item.attach if "attach" in item.model_fields_set else shared.attach
    create: dict[str, object] = {
        "type_": kind,
        "title": title,
        "id_": item.id_,
        "parent": parent,
        "fields": fields,
        "body": item.body,
        "attach": attach,
        "body_file": item.body_file,
        "transcript": item.transcript,
    }
    needs = tuple(dict.fromkeys(_names_in([parent, fields, item.body])))
    unknown = [n for n in needs if n not in named]
    if unknown:
        listed = ", ".join(f"${n}" for n in unknown)
        msg = (
            f"invalid_argument: items[{index}] names {listed}, which no item is given as its ref_as; "
            "a $name works within one call, not across calls"
        )
        hint = "give the item it means ref_as, or write its ref (type/id), the ref an earlier call returned"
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
        hint = "see intro(kinds=[…], purpose='write') for each kind's fields"
        raise InvalidArgumentError(msg, hint=hint, details={"argument": "fields", "value": unused})


def _keys_of(model: type[BaseModel]) -> str:
    """The keys ``model`` takes, as an agent writes them (a field's alias when it has one)."""
    return ", ".join(f.alias or name for name, f in model.model_fields.items())


def pointed(exc: A2KayError, place: str) -> A2KayError:
    """``exc`` with the argument it names placed in the batch: ``aspect`` of the third ref is ``refs[2].aspect``, so a client that
    maps a refusal to its item by ``details.argument`` cannot misplace it (a2kay-6cwt readability run 2). Already placed: left alone."""
    argument = exc.details.get("argument")
    if isinstance(argument, str) and not argument.startswith(place):
        exc.details["argument"] = f"{place}.{argument}"
    return exc


#: What a create item is told when it names an argument it does not take: a kind's own field is not one (a2kay-ef42).
FIELDS_ADVICE = "; a kind's own field (url, date, status…) goes in `fields`"


def invalid(argument: str, exc: ValidationError, takes: type[BaseModel] | None = None, advice: str = "") -> InvalidArgumentError:
    """A pydantic failure as the one ``invalid_argument`` an agent can act on.

    An argument the item does not take, with ``takes`` (the item's model), names the keys it does, and ``advice``
    says what to do instead when the key is a likely misreading (``fields`` on a ``read``; a2kay-ba8o.51)."""
    first = exc.errors()[0]
    # A union of models adds the member's class name to the location (`attach.Attach.local_file`); a field is never capitalised.
    where = ".".join(str(p) for p in first["loc"] if not (isinstance(p, str) and p[:1].isupper()))
    at = f"{argument}.{where}" if argument and where else where or argument
    reason = "is not an argument an item takes" if first["type"] == "extra_forbidden" else first["msg"].lower()
    shape = f"; {SENSITIVE_SHAPE}" if "sensitive" in re.split(r"[.\[\]]", at) else ""
    msg = f"invalid_argument: {at} {reason}{shape}"
    hint = f"an item takes: {_keys_of(takes)}{advice}" if takes is not None and first["type"] == "extra_forbidden" else None
    return InvalidArgumentError(msg, hint=hint, details={"argument": at})


__all__ = ["MAX_ITEMS", "Each", "Step", "bind", "invalid", "order", "plan", "plan_each", "pointed", "without_names"]
