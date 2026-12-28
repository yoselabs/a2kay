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
    is_set: bool = False
    scalar: str | None = None
    link_target: str | None = None
    node_kind: str | None = None
    enum_order: tuple[str, ...] | None = None


def _link(target: str, *, is_list: bool = False, is_set: bool = False) -> FieldType | None:
    if "|" in target and "any" in target.split("|"):
        return None
    return FieldType(is_list=is_list, is_set=is_set, link_target=target)


@functools.lru_cache(maxsize=1024)
def parse(token: str) -> FieldType | None:
    if token in SCALAR_TOKENS:
        return FieldType(scalar=token)
    if m := _LINK.match(token):
        return _link(m["target"])
    if m := _ENUM.match(token):
        values = tuple(v.strip() for v in m["values"].split("<"))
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
    if parse(token) is not None:
        return None
    return (
        f"'{token}' is not a field type — expected string, int, float, bool, datetime, object, list[…], "
        "set[string|link[…]|<inline kind>], link[<kind>|<kind>…] or link[any], list[<inline kind>] or enum[a < b]"
    )


__all__ = ["SCALAR_TOKENS", "FieldType", "parse", "type_family", "type_token_error"]
