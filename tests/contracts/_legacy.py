"""mcp-wire-v2 call -> today's tool call. DELETED when mcp-wire-v2 lands (09-benchmark D2).

The question file speaks the v2 vocabulary (`find`, `read`, `intro`) so it never changes
with the rename. This shim maps each call onto today's surface for whatever today can
express, and refuses the rest with `UnexpressibleError` — a refused call is a failed answer,
never a silently weaker question.
"""

from __future__ import annotations

from typing import Any

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import parse_anchor


class UnexpressibleError(Exception):
    """Today's surface has no way to ask this call."""


#: `find` keys that become `graph_query` arguments as they are.
_STRUCTURAL = ("type", "parent", "backlinks_of", "outgoing_of", "limit")
#: v2 `order_by` names → `graph_query(order=…)`. In the question file `date` means the
#: kind's domain time — `when` on the typed index (02-time-and-order).
_ORDER_NAMES = {"date": "when"}
#: v2 `find` keys today's surface cannot honour, with why.
_NO_EQUIVALENT = {
    "fields": "graph_query rows carry no projection",
    "mode": "search has no exact mode",
}


def translate(tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The today-tool name and arguments for one v2 call."""
    match tool:
        case "intro":
            return "meta_intro", dict(args)
        case "read":
            return "entity_read", _read(args)
        case "find":
            return _find(dict(args))
    msg = f"no v2 tool {tool!r}"
    raise UnexpressibleError(msg)


def _read(args: dict[str, Any]) -> dict[str, Any]:
    ref = str(args["ref"])
    try:
        anchor = parse_anchor(ref)
    except InvalidArgumentError as exc:
        msg = f"entity_read takes type+id; it cannot resolve {ref!r} (no alias lookup)"
        raise UnexpressibleError(msg) from exc
    out: dict[str, Any] = {"type": anchor.type, "id": anchor.id}
    if "section" in args:
        out["section"] = args["section"]
    return out


def _find(args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    # Today every entity is visible to every call, so asking to include the sensitive
    # ones is already what happens: dropping the flag keeps the question's meaning.
    args.pop("include_sensitive", None)
    for key, why in _NO_EQUIVALENT.items():
        if key in args:
            msg = f"find({key}=...): {why}"
            raise UnexpressibleError(msg)
    if "text" in args:
        text = args.pop("text")
        out: dict[str, Any] = {"query": text}
        if "type" in args:
            out["kinds"] = [args.pop("type")]
        if "limit" in args:
            out["limit"] = args.pop("limit")
        if args:
            msg = f"search cannot combine text with {sorted(args)}"
            raise UnexpressibleError(msg)
        return "search", out
    out = {key: args.pop(key) for key in _STRUCTURAL if key in args}
    if "order_by" in args:
        name = str(args.pop("order_by"))
        out["order"] = _ORDER_NAMES.get(name.lstrip("-"), name.lstrip("-"))
        if name.startswith("-"):
            out["order"] = "-" + out["order"]
    if args:  # every other key is a field filter
        out["where"] = {key: str(value) for key, value in args.items()}
    return "graph_query", out
