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

from lean_wire import derive_columns, encode_tsv, is_empty


def lean(value: Any) -> Any:
    """``value`` with every empty dict value left out, at any depth."""
    if isinstance(value, dict):
        kept = {k: lean(v) for k, v in cast("dict[str, Any]", value).items()}
        return {k: v for k, v in kept.items() if not is_empty(v)}
    if isinstance(value, list):
        return [lean(v) for v in cast("list[Any]", value)]
    return value


def _tsv_page(page: Any) -> Any:
    """``page`` with its ``items`` as one TSV string and ``_items_format: "tsv"``, when they are rows (page-tsv's wire form).

    A row's nested value (``passages``, ``fields``) stays JSON in its cell; a cell never holds a raw tab or newline."""
    if not isinstance(page, dict):
        return page
    members = cast("dict[str, Any]", page)
    rows = members.get("items")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in cast("list[Any]", rows)):
        return page
    table = cast("list[dict[str, Any]]", rows)
    return {**members, "items": encode_tsv(table, columns=derive_columns(table)), "_items_format": "tsv"}


def tsv_rows(value: Any) -> Any:
    """``value`` with its row list as TSV: its own ``items``, and the ``items`` of each question of a batch ``results``.

    Only those two places: ``catalog.items`` and the rest of a reply keep their shape."""
    if not isinstance(value, dict):
        return value
    members = cast("dict[str, Any]", value)
    results = members.get("results")
    if isinstance(results, list):
        return {**members, "results": [_tsv_page(r) for r in cast("list[Any]", results)]}
    return _tsv_page(members)


def wire_json(value: Any, *, tsv: bool = False) -> str:
    """``value`` as the compact JSON a client receives: lean, UTF-8 as itself; ``tsv`` sends its row lists as TSV."""
    data = tsv_rows(lean(value)) if tsv else lean(value)
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=str)


__all__ = ["lean", "tsv_rows", "wire_json"]
