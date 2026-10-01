"""The field type grammar, parsed in one place (ADR 0038).

    string | int | bool | datetime | object          a scalar or an open object
    list[string] | list[object]                      a list of those
    link[<kind>] | link[a|b] | link[any]             a link to one entity, of those kinds
    list[link[<kind>]] | list[link[any]]             links to several (a union works here too)
    list[<inline kind>]                              items stored inline, one node each
    enum[a < b < c]                                  one of the values, listed weakest first

Every consumer asks :func:`parse` rather than matching the string, so a new token is
added here and nowhere else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SCALAR_TOKENS: frozenset[str] = frozenset({"string", "int", "bool", "datetime", "object"})
_LIST_OF_SCALAR: frozenset[str] = frozenset({"string", "object"})

_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_LINK = re.compile(rf"^link\[(?P<target>{_NAME}(?:\|{_NAME})*)\]$")
_LIST = re.compile(r"^list\[(?P<item>.*)\]$")
_ENUM = re.compile(r"^enum\[(?P<values>.*)\]$")
_INLINE = re.compile(rf"^{_NAME}$")


@dataclass(frozen=True)
class FieldType:
    """What a type token means. Exactly one of the shapes below is set."""

    is_list: bool = False
    scalar: str | None = None
    link_target: str | None = None
    node_kind: str | None = None
    enum_order: tuple[str, ...] | None = None


def _link(target: str, *, is_list: bool = False) -> FieldType | None:
    # `any` already names every kind; in a union it would make the others mean nothing.
    if "|" in target and "any" in target.split("|"):
        return None
    return FieldType(is_list=is_list, link_target=target)


def parse(token: str) -> FieldType | None:
    """The meaning of ``token``, or ``None`` when it is not in the grammar."""
    if token in SCALAR_TOKENS:
        return FieldType(scalar=token)
    if m := _LINK.match(token):
        return _link(m["target"])
    if m := _ENUM.match(token):
        values = tuple(v.strip() for v in m["values"].split("<"))
        # An order needs two ends, and every value a name.
        return FieldType(enum_order=values) if len(values) > 1 and all(values) else None
    if m := _LIST.match(token):
        return _list_of(m["item"])
    return None


def _list_of(item: str) -> FieldType | None:
    if item in _LIST_OF_SCALAR:
        return FieldType(is_list=True, scalar=item)
    if m := _LINK.match(item):
        return _link(m["target"], is_list=True)
    if _INLINE.match(item) and item not in SCALAR_TOKENS:
        return FieldType(is_list=True, node_kind=item)
    return None


def type_token_error(token: str) -> str | None:
    """Why ``token`` is not a field type, or ``None`` when it is one."""
    if parse(token) is not None:
        return None
    return (
        f"'{token}' is not a field type — expected string, int, bool, datetime, object, list[…], "
        "link[<kind>|<kind>…] or link[any], list[<inline kind>] or enum[a < b]"
    )


__all__ = ["SCALAR_TOKENS", "FieldType", "parse", "type_token_error"]
