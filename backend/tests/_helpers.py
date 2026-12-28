from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

from any_markdown import slug

from a2kay.core.schema import FieldSpec
from a2kay.core.uri import inline_uri
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable, Coroutine, Sequence

    from pydantic import BaseModel

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.jobsdk.ctx import GraphFacadeLike
    from a2kay.routers.entity import EntityRouter
    from a2kay.services.llm import LLMAdapter
    from a2kay.wire.models import (
        AttachmentResult,
        CreateResult,
        DeleteResult,
        EntityRead,
        FindPage,
        SearchMode,
        SearchPage,
        SplitResult,
        WriteResult,
    )

T = TypeVar("T")

type Wire = object


def as_sent[R](call: Callable[..., R], **kwargs: object) -> R:
    return call(**kwargs)


def run[T](coro: Coroutine[object, object, T]) -> T:
    return asyncio.run(coro)


def write_job(layout: VaultLayout, name: str, src: str) -> Path:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    path = layout.jobs_dir / f"{name}.py"
    path.write_text(src, encoding="utf-8")
    return path


_UNESCAPE = {"t": "\t", "n": "\n", "r": "\r", "\\": "\\"}


def _cell(text: str) -> Wire:
    raw = re.sub(r"\\(.)", lambda m: _UNESCAPE.get(m.group(1), m.group(0)), text)
    if raw[:1] in "[{":
        return json.loads(raw)
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    return {"True": True, "False": False}.get(raw, raw)


def rows_of_tsv(tsv: str) -> list[dict[str, Wire]]:
    header, *lines = tsv.rstrip("\n").split("\n")
    columns = [re.sub(r"\\(.)", lambda m: _UNESCAPE.get(m.group(1), m.group(0)), c) for c in header.split("\t")]
    return [{col: _cell(cell) for col, cell in zip(columns, line.split("\t"), strict=False) if cell != ""} for line in lines]


def untsv(reply: Wire) -> Wire:
    if isinstance(reply, dict):
        out = {k: untsv(v) for k, v in reply.items() if not (k.startswith("_") and k.endswith("_format"))}
        for key in ("items", "outline", "links", "fields"):
            if reply.get(f"_{key}_format") == "tsv" and isinstance(reply.get(key), str):
                rows = rows_of_tsv(as_str(reply[key]))
                out[key] = [
                    {**r, "id": slug(as_str(r["heading"]))} if key == "outline" and "id" not in r and "heading" in r else r for r in rows
                ]
        return out
    if isinstance(reply, list):
        return [untsv(v) for v in reply]
    return reply


def structured(result: object) -> dict[str, Wire]:
    content = getattr(result, "structured_content", None)
    if content is None:
        blocks = getattr(result, "content", None) or []
        text = getattr(blocks[0], "text", None) if blocks else None
        content = untsv(json.loads(text)) if isinstance(text, str) else None
    assert isinstance(content, dict), f"expected a reply object, got {content!r}"
    return content


def reply_of(result: object) -> dict[str, Wire]:
    out = dict(structured(result))
    blocks = getattr(result, "content", None) or []
    out["notices"] = [t for b in blocks[1:] if isinstance(t := getattr(b, "text", None), str)]
    return out


def one_row(conn: sqlite3.Connection, sql: str, params: list[object] | None = None) -> tuple[object, ...]:
    row: tuple[object, ...] | None = conn.execute(sql, params or []).fetchone()
    assert row is not None, f"query returned no row: {sql}"
    return row


def latest(router: EntityRouter, type_or_ref: str, id_: str | None = None) -> str:
    ref = type_or_ref if id_ is None else f"{type_or_ref}/{id_}"
    return run(router.read(ref=ref)).meta.version


def decider(router: EntityRouter) -> dict[str, object]:
    return {"decided_by": run(router.create(type_="person", title="Ada Quill")).ref, "source_lost": "fixture"}


class FakeCtxBase:
    graph: GraphFacadeLike
    llm: LLMAdapter
    config: BaseModel

    def read(self, *, ref: str, section: str | None = None) -> EntityRead:
        raise NotImplementedError

    def list(self, *, type_: str, limit: int = 50, cursor: str | None = None) -> FindPage:
        raise NotImplementedError

    def create(self, **kwargs: object) -> CreateResult:
        raise NotImplementedError

    def update(self, **kwargs: object) -> WriteResult:
        raise NotImplementedError

    def delete(self, **kwargs: object) -> DeleteResult:
        raise NotImplementedError

    def attachment(self, *, ref: str, name: str | None = None) -> AttachmentResult:
        raise NotImplementedError

    def write_distilled(self, **kwargs: object) -> WriteResult:
        raise NotImplementedError

    def write_projection(self, **kwargs: object) -> WriteResult:
        raise NotImplementedError

    def split(self, **kwargs: object) -> SplitResult:
        raise NotImplementedError

    def search(self, query: str, *, kinds: Sequence[str] | None = None, mode: SearchMode = "hybrid", limit: int = 8) -> SearchPage:
        raise NotImplementedError


def statements_field() -> FieldSpec:
    store = OntologyStore(dir_=Path(__file__).parent / "fixture_kinds")
    store.load()
    statement = store.inline_kinds["statement"]
    return FieldSpec(name="statements", type="set[statement]", fields=statement.fields, item_key=statement.key)


def assessment_uri(owner_uri: str, content: str) -> str:
    return inline_uri("statement", owner_uri, content)


def _wire(page: object) -> dict[str, Wire]:
    if isinstance(page, dict):
        return page
    dump = getattr(page, "model_dump", None)
    assert dump is not None, f"not a page: {page!r}"
    data: dict[str, Wire] = dump(mode="json")
    return data


def assert_page_invariants(page: object, *, offset: int, limit: int, single_valued_facet: bool = False) -> None:
    data = _wire(page)
    items = maps(data.get("items", []))
    n = len(items)
    shown_related = sum(1 for row in items if row.get("match") == "related")
    total = as_int(data["total"]) if "total" in data else n - shown_related
    related = as_int(data.get("related") or shown_related)
    reach = total + related
    assert n <= limit, f"{n} rows over limit {limit}"
    assert offset + n <= reach, f"offset {offset} + {n} rows > total {total} + related {related}"
    counted = "related" in data or data.get("next_cursor") is None
    assert not counted or (data.get("next_cursor") is not None) == (offset + n < reach), (
        f"next_cursor {'set' if data.get('next_cursor') else 'absent'} at {offset + n} of {reach}"
    )
    refs = [row["ref"] for row in items]
    assert len(set(refs)) == n, f"an entity came back twice: {refs}"
    shown = sum(1 for row in items if row.get("match") == "related")
    assert shown <= related, f"{shown} related rows shown, over related {related}"
    for facets in maps(data.get("counts") or []):
        counts = [as_int(v["count"]) for v in maps(facets["values"])]
        assert all(c <= total for c in counts), f"a facet count is over total {total}: {counts}"
        if single_valued_facet and not facets.get("truncated"):
            assert sum(counts) == total, f"facet counts sum {sum(counts)} != total {total}, and not truncated"


def walk_pages(call: Callable[[str | None], object], *, limit: int, single_valued_facet: bool = False) -> list[dict[str, Wire]]:
    rows: list[dict[str, Wire]] = []
    cursor: str | None = None
    for _ in range(1000):
        data = _wire(call(cursor))
        assert_page_invariants(data, offset=len(rows), limit=limit, single_valued_facet=single_valued_facet)
        rows += maps(data.get("items", []))
        next_cursor = data.get("next_cursor")
        cursor = None if next_cursor is None else as_str(next_cursor)
        if cursor is None:
            refs = [r["ref"] for r in rows]
            assert len(set(refs)) == len(refs), f"an entity appeared on two pages: {refs}"
            walked = sum(1 for r in rows if r.get("match") == "related")
            assert walked == (data.get("related") or 0), f"{walked} related rows walked, related says {data.get('related')}"
            return rows
    msg = "the cursor never ended"
    raise AssertionError(msg)


def as_map(value: object) -> dict[str, object]:
    assert isinstance(value, dict), f"expected a mapping, got {value!r}"
    return value


def as_list(value: object) -> list[object]:
    assert isinstance(value, list), f"expected a list, got {value!r}"
    return value


def as_str(value: object) -> str:
    assert isinstance(value, str), f"expected a string, got {value!r}"
    return value


def maps(value: object) -> list[dict[str, object]]:
    return [as_map(item) for item in as_list(value)]


def as_int(value: object) -> int:
    assert isinstance(value, int) and not isinstance(value, bool), f"expected an int, got {value!r}"
    return value


def dig(value: object, *path: str | int) -> object:
    for step in path:
        value = as_map(value)[step] if isinstance(step, str) else as_list(value)[step]
    return value
