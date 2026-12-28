from __future__ import annotations

import json
from typing import TypeGuard, cast, overload

from any_markdown import slug
from lean_wire import derive_columns, encode_tsv, is_empty


@overload
def lean(value: dict[str, object]) -> dict[str, object]: ...
@overload
def lean(value: object) -> object: ...
def lean(value: object) -> object:
    if isinstance(value, dict):
        kept = {k: lean(v) for k, v in cast("dict[str, object]", value).items()}
        return {k: v for k, v in kept.items() if not is_empty(v)}
    if isinstance(value, list):
        return [lean(v) for v in cast("list[object]", value)]
    return value


def _tsv_page(page: object) -> object:
    if not isinstance(page, dict):
        return page
    members = cast("dict[str, object]", page)
    rows = members.get("items")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in cast("list[object]", rows)):
        return page
    table = _neighbours_by_ref([_agent_row(r) for r in cast("list[dict[str, object]]", rows)])
    packed = encode_tsv(table, columns=derive_columns(table))
    return {**_without_counters(members, len(table)), "items": packed, "_items_format": "tsv"}


def _untitled(neighbour: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in neighbour.items() if k != "title"}


def _neighbours_by_ref(table: list[dict[str, object]]) -> list[dict[str, object]]:
    refs = {r["ref"] for r in table if isinstance(r.get("ref"), str)}
    out: list[dict[str, object]] = []
    for row in table:
        near = row.get("related")
        if not isinstance(near, list):
            out.append(row)
            continue
        kept: list[object] = []
        for n in cast("list[object]", near):
            ref = cast("dict[str, object]", n).get("ref") if isinstance(n, dict) else None
            if ref in refs:
                kept.append(_untitled(cast("dict[str, object]", n)))
                continue
            if isinstance(ref, str):
                refs.add(ref)
            kept.append(n)
        out.append({**row, "related": kept})
    return out


def _without_counters(page: dict[str, object], shown: int) -> dict[str, object]:
    total = page.get("total")
    complete = isinstance(total, int) and 0 < total <= shown and "next_cursor" not in page
    return {k: v for k, v in page.items() if not (k == "related" or (k == "total" and complete))}


_FULL_MATCHES = frozenset({"name", "text"})


def _agent_row(row: dict[str, object]) -> dict[str, object]:
    ref = row.get("ref")
    drop = set()
    if isinstance(ref, str) and row.get("type") == ref.split("/", 1)[0]:
        drop.add("type")
    if row.get("match") in _FULL_MATCHES:
        drop.add("match")
    return {k: v for k, v in row.items() if k not in drop} if drop else row


def _outline_row(row: dict[str, object]) -> dict[str, object]:
    heading = row.get("heading")
    named = isinstance(heading, str) and slug(heading) == row.get("id")
    ordered = {k: row[k] for k in ("heading", "level", "chars") if k in row}
    return ordered if named else {**ordered, "id": row.get("id")}


def _tsv_outline(read: object) -> object:
    if not isinstance(read, dict):
        return read
    members = cast("dict[str, object]", read)
    rows = members.get("outline")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in cast("list[object]", rows)):
        return read
    table = [_outline_row(r) for r in cast("list[dict[str, object]]", rows)]
    return {**members, "outline": encode_tsv(table, columns=["heading", "level", "chars", "id"]), "_outline_format": "tsv"}


def _tsv_kinds(reply: object) -> object:
    if not isinstance(reply, dict):
        return reply
    members = cast("dict[str, object]", reply)
    kinds = members.get("kinds")
    if not isinstance(kinds, list):
        return reply
    out: list[object] = []
    for kind in cast("list[object]", kinds):
        rows = cast("dict[str, object]", kind).get("fields") if isinstance(kind, dict) else None
        if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in cast("list[object]", rows)):
            out.append(kind)
            continue
        table = cast("list[dict[str, object]]", rows)
        out.append({**cast("dict[str, object]", kind), "fields": encode_tsv(table, columns=derive_columns(table)), "_fields_format": "tsv"})
    return {**members, "kinds": out}


def _link_row(row: dict[str, object], read_ref: object) -> dict[str, object]:
    text = row.get("text")
    named = [r for r in (read_ref, row.get("ref")) if isinstance(r, str)]
    if isinstance(text, str) and any(text == r or text.startswith(f"{r}|") for r in named):
        return {k: v for k, v in row.items() if k != "text"}
    return row


def _tsv_links(read: object) -> object:
    if not isinstance(read, dict):
        return read
    members = cast("dict[str, object]", read)
    rows = members.get("links")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in cast("list[object]", rows)):
        return read
    table = [_link_row(r, members.get("ref")) for r in cast("list[dict[str, object]]", rows)]
    return {**members, "links": encode_tsv(table, columns=derive_columns(table)), "_links_format": "tsv"}


def _counted_sections(item: object) -> object:
    if not isinstance(item, dict):
        return item
    members = cast("dict[str, object]", item)
    out = dict(members)
    catalog = members.get("catalog")
    if isinstance(catalog, dict):
        cards = cast("dict[str, object]", catalog)
        listed = cards.get("items")
        if isinstance(listed, list) and cards.get("total") == len(cast("list[object]", listed)):
            out["catalog"] = {k: v for k, v in cards.items() if k != "total"}
    asks = members.get("asks")
    if isinstance(asks, dict) and cast("dict[str, object]", asks) == {"total": 0}:
        del out["asks"]
    return out


def _agent_item(item: object) -> object:
    return _counted_sections(_tsv_kinds(_tsv_links(_tsv_outline(_tsv_page(item)))))


def tsv_rows(value: object) -> object:
    if not isinstance(value, dict):
        return value
    members = cast("dict[str, object]", value)
    results = members.get("results")
    if isinstance(results, list):
        return {**members, "results": [_agent_item(r) for r in cast("list[object]", results)]}
    return _agent_item(members)


def _is_refusal(item: object) -> TypeGuard[dict[str, object]]:
    return isinstance(item, dict) and "code" in item and "message" in item and "ref" not in item


def refusals_once(value: object) -> object:
    if not isinstance(value, dict):
        return value
    members = cast("dict[str, object]", value)
    results = members.get("results")
    if not isinstance(results, list) or not any(_is_refusal(r) for r in cast("list[object]", results)):
        return value
    refused = [r for r in cast("list[object]", results) if _is_refusal(r)]
    hints = {r.get("hint") for r in refused}
    shared = next(iter(hints)) if len(hints) == 1 and len(refused) > 1 else None
    out: list[object] = []
    for item in cast("list[object]", results):
        if not _is_refusal(item):
            out.append(item)
            continue
        refusal = item
        message = str(refusal["message"]).removeprefix(f"{refusal['code']}: ")
        out.append({k: (message if k == "message" else v) for k, v in refusal.items() if not (shared is not None and k == "hint")})
    return {**members, "results": out, **({"hint": shared} if shared is not None else {})}


def wire_json(value: object, *, tsv: bool = False) -> str:
    data = tsv_rows(refusals_once(lean(value))) if tsv else lean(value)
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False, default=str)


__all__ = ["lean", "refusals_once", "tsv_rows", "wire_json"]
