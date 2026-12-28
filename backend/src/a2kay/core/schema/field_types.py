"""The field type grammar, parsed in one place (ADR 0038).

    string | int | float | bool | datetime | object   a scalar or an open object
    list[string] | list[object]                      a list of those
    link[<kind>] | link[a|b] | link[any]             a link to one entity, of those kinds
    list[link[<kind>]] | list[link[any]]             links to several (a union works here too)
    list[<inline kind>]                              items stored inline, one node each
    set[string] | set[link[…]] | set[<inline kind>]  members with no order and no duplicates
    enum[a < b < c]                                  one of the values, listed weakest first

A ``list`` keeps its values in order and is replaced whole; a ``set`` changes by ``add``
and ``remove`` (fields-sets). ``set[object]`` is not a type: an object has nothing to match on.

Every consumer asks :func:`parse` rather than matching the string, so a new token is
added here and nowhere else.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass

SCALAR_TOKENS: frozenset[str] = frozenset({"string", "int", "float", "bool", "datetime", "object"})
_LIST_OF_SCALAR: frozenset[str] = frozenset({"string", "object"})

_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_LINK = re.compile(rf"^link\[(?P<target>{_NAME}(?:\|{_NAME})*)\]$")
_LIST = re.compile(r"^(?P<shape>list|set)\[(?P<item>.*)\]$")
_ENUM = re.compile(r"^enum\[(?P<values>.*)\]$")
_INLINE = re.compile(rf"^{_NAME}$")


@dataclass(frozen=True)
class FieldType:
    """What a type token means. Exactly one of the shapes below is set."""

    is_list: bool = False
    #: A set is a list too (``is_list``): every reader of list values reads a set the same way.
    is_set: bool = False
    scalar: str | None = None
    link_target: str | None = None
    node_kind: str | None = None
    enum_order: tuple[str, ...] | None = None


def _link(target: str, *, is_list: bool = False, is_set: bool = False) -> FieldType | None:
    # `any` already names every kind; in a union it would make the others mean nothing.
    if "|" in target and "any" in target.split("|"):
        return None
    return FieldType(is_list=is_list, is_set=is_set, link_target=target)


@functools.lru_cache(maxsize=1024)
def parse(token: str) -> FieldType | None:
    """The meaning of ``token``, or ``None`` when it is not in the grammar.

    Kept per token: a vault has a few dozen, and every field of every entity a write validates
    or a read renders asks again. The answer is frozen, so one can be shared."""
    if token in SCALAR_TOKENS:
        return FieldType(scalar=token)
    if m := _LINK.match(token):
        return _link(m["target"])
    if m := _ENUM.match(token):
        values = tuple(v.strip() for v in m["values"].split("<"))
        # An order needs two ends, and every value a name.
        return FieldType(enum_order=values) if len(values) > 1 and all(values) else None
    if m := _LIST.match(token):
        return _list_of(m["item"], is_set=m["shape"] == "set")
    return None


def _list_of(item: str, *, is_set: bool) -> FieldType | None:
    if item in _LIST_OF_SCALAR:
        return None if is_set and item == "object" else FieldType(is_list=True, is_set=is_set, scalar=item)
    if m := _LINK.match(item):
        return _link(m["target"], is_list=True, is_set=is_set)
    if _INLINE.match(item) and item not in SCALAR_TOKENS:
        return FieldType(is_list=True, is_set=is_set, node_kind=item)
    return None


def type_family(token: str) -> str:
    """What a field's value is, for the rule that a field name has one type across the vault.

    The shape and the kind of value, not the details of it: links to different kinds are one
    type (``link``), and an enum is the string it constrains. ``set[link[a]]`` and ``set[link[b]]``
    agree; ``string`` and ``set[link[person]]`` do not. A token outside the grammar is its own family.
    """
    parsed = parse(token)
    if parsed is None:
        return token
    if parsed.enum_order is not None:
        base = "string"
    elif parsed.link_target is not None:
        base = "link"
    elif parsed.node_kind is not None:
        base = "inline"
    else:
        base = parsed.scalar or token
    if not parsed.is_list:
        return base
    return f"{'set' if parsed.is_set else 'list'}[{base}]"


def type_token_error(token: str) -> str | None:
    """Why ``token`` is not a field type, or ``None`` when it is one."""
    if parse(token) is not None:
        return None
    return (
        f"'{token}' is not a field type — expected string, int, float, bool, datetime, object, list[…], "
        "set[string|link[…]|<inline kind>], link[<kind>|<kind>…] or link[any], list[<inline kind>] or enum[a < b]"
    )


__all__ = ["SCALAR_TOKENS", "FieldType", "parse", "type_family", "type_token_error"]
