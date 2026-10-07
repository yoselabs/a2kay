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

``extra`` merges too, as a JSON merge patch (RFC 7396): a plain read leaves it out, so a
writer adding one key never saw the others (extra-merges-on-update). A key with a value
sets it, ``null`` removes it, a key not sent is kept; nested mappings merge the same way,
lists are replaced. An ``extra`` left with no keys is removed.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, cast

from a2kay.core.link import Link, parse_link

if TYPE_CHECKING:
    from collections.abc import Sequence

DELETE = "$delete"
#: The one field merged by key rather than replaced: reads omit it (``entity_view.OMITTED_FIELDS``).
EXTRA = "extra"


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


def merge_patch(stored: object, patch: object) -> object:
    """RFC 7396: ``patch`` applied to ``stored``. A non-mapping patch replaces; ``None`` removes."""
    if not isinstance(patch, Mapping):
        return patch
    out: dict[str, Any] = dict(cast("Mapping[str, Any]", stored)) if isinstance(stored, Mapping) else {}
    for key, value in cast("Mapping[str, Any]", patch).items():
        if value is None:
            out.pop(key, None)
        else:
            out[key] = merge_patch(out.get(key), value)
    return out


def apply_fields(target: dict[str, Any], sent: Mapping[str, Any], item_keys: Mapping[str, str]) -> None:
    """Write ``sent`` into ``target`` in place, merged as :func:`merge_fields` says."""
    target.update(merge_fields(target, sent, item_keys))
    if EXTRA in sent and target.get(EXTRA) == {}:
        del target[EXTRA]


def merge_fields(current: Mapping[str, Any], sent: Mapping[str, Any], item_keys: Mapping[str, str]) -> dict[str, Any]:
    """``sent`` with every inline-item list merged into ``current``'s list of that field,
    and ``extra`` merge-patched into ``current``'s.

    A field with no stored list (absent, or unset in the same write) takes the sent
    list as it is, minus any ``$delete`` items.
    """
    out = dict(sent)
    if isinstance(sent.get(EXTRA), Mapping):
        out[EXTRA] = merge_patch(current.get(EXTRA), sent[EXTRA])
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
        if item.get(key) is not None and _same_key(candidate.get(key), item[key]):
            return i
    return None


def _same_key(stored: object, sent: object) -> bool:
    """Whether two key values name the same item. A link key (an employment's ``company``)
    matches across spellings: a resolved link and the same link as the file stores it, or
    a name-only link and the anchored link with that name."""
    if not isinstance(stored, Link) and not isinstance(sent, Link):
        return stored == sent
    kinds = {v.ref.type for v in (stored, sent) if isinstance(v, Link) and v.ref is not None}
    a, b = parse_link(stored, kinds), parse_link(sent, kinds)
    if a is None or b is None:
        return False
    if a.ref is not None and b.ref is not None:
        return a.ref == b.ref
    return a.text == b.text or a.anchor == b.anchor


__all__ = ["DELETE", "EXTRA", "apply_fields", "merge_fields", "merge_items", "merge_patch", "replacing"]
