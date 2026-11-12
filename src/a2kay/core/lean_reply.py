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
    table = [_agent_row(r) for r in cast("list[dict[str, Any]]", rows)]
    return {**members, "items": encode_tsv(table, columns=derive_columns(table)), "_items_format": "tsv"}


#: The ``match`` values a row leaves out on the agent wire: the query is its name, or every word occurs. They are the
#: matches ``total`` counts; a blank match says so, and ``partial`` and ``related`` rows keep theirs (a2kay-6cwt.10).
_FULL_MATCHES = frozenset({"name", "text"})


def _agent_row(row: dict[str, Any]) -> dict[str, Any]:
    """``row`` without what the agent has already: a ``type`` its ``ref`` says (the part before the slash), and a full ``match``."""
    ref = row.get("ref")
    drop = set()
    if isinstance(ref, str) and row.get("type") == ref.split("/", 1)[0]:
        drop.add("type")
    if row.get("match") in _FULL_MATCHES:
        drop.add("match")
    return {k: v for k, v in row.items() if k not in drop} if drop else row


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
