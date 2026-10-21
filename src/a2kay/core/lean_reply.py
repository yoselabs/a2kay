"""A reply leaves out what is empty (a2kay-wl94.22): one notion of absence, applied once at the wire.

``lean_wire.is_empty`` is the predicate (``None``, ``""``, ``[]``, ``{}`` are absent; ``0`` and
``False`` are values). ``lean_wire.prune_dict`` drops the empty keys of one dict; a reply nests,
so this walks it. A dict that is empty only once its own empty keys are gone goes too. A list
keeps every element, because a position can mean something to a reader (a row, a pair).

The MCP servers apply it to a result (``mcp/server.py``) and the CLI to what it prints
(``cli/render.py``); no verb prunes its own reply.
"""

from __future__ import annotations

import json
from typing import Any, cast

from lean_wire import is_empty


def lean(value: Any) -> Any:
    """``value`` with every empty dict value left out, at any depth."""
    if isinstance(value, dict):
        kept = {k: lean(v) for k, v in cast("dict[str, Any]", value).items()}
        return {k: v for k, v in kept.items() if not is_empty(v)}
    if isinstance(value, list):
        return [lean(v) for v in cast("list[Any]", value)]
    return value


def wire_json(value: Any) -> str:
    """``value`` as the compact JSON a client receives: lean, UTF-8 as itself."""
    return json.dumps(lean(value), separators=(",", ":"), ensure_ascii=False, default=str)


__all__ = ["lean", "wire_json"]
