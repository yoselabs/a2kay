"""How ``update`` changes an entity's fields: one rule at every depth (fields-sets).

- ``fields``: ``None`` removes the key. A mapping sent for an ``object`` field (``extra``
  is one) is merged into the stored mapping as a JSON merge patch (RFC 7396): a key with a
  value sets it, ``None`` removes it, a key not sent is kept. object other value replaces.
- ``remove``: drops each member of a ``set[…]`` field that a sent member matches.
- ``add``: appends each sent member no stored one matches; a matched inline item has the
  sent fields replaced and keeps the rest.

``add`` and ``remove`` are shaped like ``fields``: a set inside an object is reached by
nesting (``{"relationship": {"influences": [...]}}``). They apply after ``fields``,
``remove`` first, so removing every member and adding new ones in one write replaces a
set. A set or a top-level mapping left with nothing is removed. Which fields are sets, and
that ``fields`` never names one, the update verb checks before anything reaches here.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, cast

from a2kay.core.link import Link, parse_link

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.schema import FieldSpec

_Change = Callable[[list[object], "Sequence[object]", "FieldSpec", "Collection[str]"], list[object]]


def apply_patch(
    target: dict[str, object],
    specs: Sequence[FieldSpec],
    kinds: Collection[str],
    *,
    fields: Mapping[str, object] = {},
    add: Mapping[str, object] = {},
    remove: Mapping[str, object] = {},
) -> None:
    """Apply ``fields``, then ``remove``, then ``add`` to ``target`` in place."""
    for name, value in fields.items():
        spec = _spec(specs, name)
        if value is None:
            target.pop(name, None)
        elif isinstance(value, Mapping) and spec is not None and spec.type == "object":
            _put_or_drop(target, name, merge_patch(target.get(name), value))
        else:
            target[name] = value
    _members(target, specs, kinds, remove, _without)
    _members(target, specs, kinds, add, _with)


def merge_patch(stored: object, patch: object) -> object:
    """RFC 7396: ``patch`` applied to ``stored``. A non-mapping patch replaces; ``None`` removes."""
    if not isinstance(patch, Mapping):
        return patch
    out: dict[str, object] = dict(cast("Mapping[str, object]", stored)) if isinstance(stored, Mapping) else {}
    for key, value in cast("Mapping[str, object]", patch).items():
        if value is None:
            out.pop(key, None)
        else:
            out[key] = merge_patch(out.get(key), value)
    return out


def same_member(stored: object, sent: object, spec: FieldSpec, kinds: Collection[str]) -> bool:
    """Whether ``sent`` names the member ``stored`` is: an inline item by ``id``, else its
    key; a link by the entity it names in any spelling; anything else by equality."""
    if spec.item_key is not None:
        if not isinstance(stored, Mapping) or not isinstance(sent, Mapping):
            return False
        held, given = cast("Mapping[str, object]", stored), cast("Mapping[str, object]", sent)
        if held.get("id") is not None and given.get("id") is not None:
            same: bool = held["id"] == given["id"]
            return same
        key = spec.item_key
        sub = _spec(spec.fields or (), key)
        return given.get(key) is not None and _same(held.get(key), given[key], sub, kinds)
    return _same(stored, sent, spec, kinds)


def member_label(member: object, spec: FieldSpec, kinds: Collection[str]) -> str:
    """How a result names one member: a link's ref (its text while unbound), an inline
    item's key value, a string as itself."""
    if spec.item_key is not None and isinstance(member, Mapping):
        member = cast("Mapping[str, object]", member).get(spec.item_key)
        sub = _spec(spec.fields or (), spec.item_key)
        spec = sub if sub is not None else spec
    if spec.link_target is not None and (link := parse_link(member, kinds)) is not None:
        return link.anchor
    return str(member)


def _same(stored: object, sent: object, spec: FieldSpec | None, kinds: Collection[str]) -> bool:
    plain = spec is None or spec.link_target is None
    if plain and not isinstance(stored, Link) and not isinstance(sent, Link):
        return stored == sent
    a, b = parse_link(stored, kinds), parse_link(sent, kinds)
    if a is None or b is None:
        return False
    if a.ref is not None and b.ref is not None:
        return a.ref == b.ref
    return a.text == b.text or a.anchor == b.anchor


def _members(
    target: dict[str, object], specs: Sequence[FieldSpec], kinds: Collection[str], doc: Mapping[str, object], change: _Change
) -> None:
    for name, value in doc.items():
        spec = _spec(specs, name)
        if spec is None:
            continue
        stored = target.get(name)
        if spec.is_set:
            items = list(cast("list[object]", stored)) if isinstance(stored, list) else []
            out = change(list(items), cast("Sequence[object]", value), spec, kinds)
            if out != items or not out:
                _put_or_drop(target, name, out)
        elif isinstance(value, Mapping):
            inner: dict[str, object] = dict(cast("Mapping[str, object]", stored)) if isinstance(stored, Mapping) else {}
            before = dict(inner)
            _members(inner, spec.fields or (), kinds, cast("Mapping[str, object]", value), change)
            if inner != before or not inner:
                _put_or_drop(target, name, inner)


def _without(items: list[object], sent: Sequence[object], spec: FieldSpec, kinds: Collection[str]) -> list[object]:
    return [item for item in items if not any(same_member(item, member, spec, kinds) for member in sent)]


def _with(items: list[object], sent: Sequence[object], spec: FieldSpec, kinds: Collection[str]) -> list[object]:
    for member in sent:
        at = next((i for i, item in enumerate(items) if same_member(item, member, spec, kinds)), None)
        if at is None:
            items.append(dict(cast("Mapping[str, object]", member)) if isinstance(member, Mapping) else member)
        elif isinstance(member, Mapping):
            items[at] = {**cast("Mapping[str, object]", items[at]), **cast("Mapping[str, object]", member)}
    return items


def _put_or_drop(target: dict[str, object], name: str, value: object) -> None:
    if value in ({}, []):
        target.pop(name, None)
    else:
        target[name] = value


def _spec(specs: Sequence[FieldSpec], name: str) -> FieldSpec | None:
    return next((s for s in specs if s.name == name), None)


__all__ = ["apply_patch", "member_label", "merge_patch", "same_member"]
