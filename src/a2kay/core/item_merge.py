"""Keyed merge of inline-item lists — how ``update`` changes one item of a list.

An agent changing one statement sends that one statement, not the whole list: a list
rewritten by an agent can drop or alter its siblings. The shape is Kubernetes'
strategic merge: a merge patch whose lists of keyed items merge item by item.

- A sent item matches a stored one by ``id`` when both have one, else by the inline
  kind's key field (a statement's ``content``).
- A matched item has the sent fields replaced and keeps the rest.
- An unmatched item is appended; stored items not sent are unchanged.
- ``{key…, "$delete": true}`` removes the matched item. One that matches nothing is
  ignored, so a retried delete is not an error. ``$delete`` is never stored.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

DELETE = "$delete"


def merge_items(stored: Sequence[Any], sent: Sequence[Any], *, key: str) -> list[Any]:
    """``stored`` with each of ``sent`` merged into it by key."""
    merged: list[Any] = list(stored)
    for item in sent:
        if not isinstance(item, dict):
            merged.append(item)
            continue
        at = _find(merged, item, key)
        if item.get(DELETE):
            if at is not None:
                del merged[at]
            continue
        if at is None:
            merged.append(dict(item))
        else:
            merged[at] = {**merged[at], **item}
    return merged


def replacing(stored: Sequence[Any], new: Sequence[Any], *, key: str) -> list[Any]:
    """What to send so the merge leaves exactly ``new``: a delete per stored item, then ``new``.

    For a writer that owns the whole list (a re-migration from its source), not for an
    agent editing one item.
    """
    deletes = [{key: item[key], DELETE: True} for item in stored if isinstance(item, dict) and item.get(key) is not None]
    return [*deletes, *new]


def merge_fields(current: Mapping[str, Any], sent: Mapping[str, Any], item_keys: Mapping[str, str]) -> dict[str, Any]:
    """``sent`` with every inline-item list merged into ``current``'s list of that field.

    A field with no stored list (absent, or unset in the same write) takes the sent
    list as it is, minus any ``$delete`` items.
    """
    out = dict(sent)
    for field, key in item_keys.items():
        value = sent.get(field)
        if not isinstance(value, list):
            continue
        base = current.get(field)
        out[field] = merge_items(base if isinstance(base, list) else [], value, key=key)
    return out


def _find(items: Sequence[Any], item: Mapping[str, Any], key: str) -> int | None:
    for i, candidate in enumerate(items):
        if not isinstance(candidate, dict):
            continue
        if item.get("id") is not None and candidate.get("id") is not None:
            if candidate["id"] == item["id"]:
                return i
            continue
        if item.get(key) is not None and candidate.get(key) == item[key]:
            return i
    return None


__all__ = ["DELETE", "merge_fields", "merge_items", "replacing"]
