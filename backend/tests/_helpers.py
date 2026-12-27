"""Helpers importable from every test module.

Separate from `conftest.py` because these are plain functions, not fixtures —
`tests` is a package, so `from tests._helpers import run` resolves from any
subdirectory.
"""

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

# What a test reads out of a reply: JSON the wire carries, of no shape the type checker knows. A test
# narrows the part it reads (`as_map`, `as_list`, `dig`), so a wrong shape fails as an assertion.
type Wire = object


def as_sent[R](call: Callable[..., R], **kwargs: object) -> R:
    """``call`` with the arguments as an agent sent them: untyped, whatever they hold, so a test can pass a
    value the signature refuses and see the verb's own refusal."""
    return call(**kwargs)


def run[T](coro: Coroutine[object, object, T]) -> T:
    """Drive one coroutine to completion on a fresh event loop.

    a2kay's verbs are `async def` and the suite drives them with `asyncio.run`
    rather than pytest-asyncio (AGENTS.md §2). This existed as 28 byte-identical
    private copies before it existed once.

    Typed over `Coroutine`, not `Awaitable`: `asyncio.run` accepts only a
    coroutine, so the looser annotation would type-check calls that fail at
    runtime.
    """
    return asyncio.run(coro)


def write_job(layout: VaultLayout, name: str, src: str) -> Path:
    """Write `src` as the job `name` in this vault's jobs directory.

    Five modules defined this, byte-identical. The jobs directory is created here
    because `install_bootstrap` does not make one: a vault with no jobs is the
    normal case, and `discover` treats an absent directory as empty.
    """
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    path = layout.jobs_dir / f"{name}.py"
    path.write_text(src, encoding="utf-8")
    return path


_UNESCAPE = {"t": "\t", "n": "\n", "r": "\r", "\\": "\\"}


def _cell(text: str) -> Wire:
    """One TSV cell back to a value, as the codec wrote it: a JSON blob, an int, a bool or the text."""
    raw = re.sub(r"\\(.)", lambda m: _UNESCAPE.get(m.group(1), m.group(0)), text)
    if raw[:1] in "[{":
        return json.loads(raw)
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    return {"True": True, "False": False}.get(raw, raw)


def rows_of_tsv(tsv: str) -> list[dict[str, Wire]]:
    """The rows of a page-tsv ``items`` string (header line, one row per line); an empty cell is a key left out."""
    header, *lines = tsv.rstrip("\n").split("\n")
    columns = [re.sub(r"\\(.)", lambda m: _UNESCAPE.get(m.group(1), m.group(0)), c) for c in header.split("\t")]
    return [{col: _cell(cell) for col, cell in zip(columns, line.split("\t"), strict=False) if cell != ""} for line in lines]


def untsv(reply: Wire) -> Wire:
    """``reply`` with every page-tsv string (``items``, ``outline``, ``links``), at any depth of a ``results`` list, read back as rows.

    An outline row with no ``id`` has its heading's slug, as the agent reads it (a2kay-6cwt.19)."""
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
    """A tool call's reply as a dict: its `structured_content`, or the JSON of its first text block.

    The agent surface sends a successful reply once, as text (a2kay-6cwt.17), with a row list as TSV
    (a2kay-6cwt.9): read back here as the rows it was. The CLI endpoint and an error still carry
    `structured_content`. Either way a `None` or a non-object here is a verb that stopped
    answering with a model: a test failure worth reading, rather than the `NoneType is not subscriptable`
    the caller would otherwise get two lines later.
    """
    content = getattr(result, "structured_content", None)
    if content is None:
        blocks = getattr(result, "content", None) or []
        text = getattr(blocks[0], "text", None) if blocks else None
        content = untsv(json.loads(text)) if isinstance(text, str) else None
    assert isinstance(content, dict), f"expected a reply object, got {content!r}"
    return content


def reply_of(result: object) -> dict[str, Wire]:
    """A successful call's reply as the use-case steps see it: `structured()` plus `notices`, the text blocks after the first."""
    out = dict(structured(result))
    blocks = getattr(result, "content", None) or []
    out["notices"] = [t for b in blocks[1:] if isinstance(t := getattr(b, "text", None), str)]
    return out


def one_row(conn: sqlite3.Connection, sql: str, params: list[object] | None = None) -> tuple[object, ...]:
    """`conn.execute(...).fetchone()`, asserted present.

    A count query always returns a row, so `fetchone()`'s Optional is about the
    queries that do not — and a test that indexes it blind reports a TypeError
    instead of the query that came back empty.
    """
    row: tuple[object, ...] | None = conn.execute(sql, params or []).fetchone()
    assert row is not None, f"query returned no row: {sql}"
    return row


def latest(router: EntityRouter, type_or_ref: str, id_: str | None = None) -> str:
    """The entity's current version — what an ``update`` must carry (update-merges-items).

    Takes a ``type/id`` ref, or the type and id apart.
    """
    ref = type_or_ref if id_ is None else f"{type_or_ref}/{id_}"
    return run(router.read(ref=ref)).meta.version


def decider(router: EntityRouter) -> dict[str, object]:
    """What a decision needs to be written: a ``decided_by`` person who exists, made on first use, and
    ``source_lost`` for the record it names none of (ADR 0065).

    Returned as a one-key ``fields`` dict: a call with no other fields passes it whole, and one
    with some spreads it (``fields={**decider(entity), "status": "accepted"}``). Asking again
    answers with the same person: an identical create returns the first entity.
    """
    return {"decided_by": run(router.create(type_="person", title="Ada Quill")).ref, "source_lost": "fixture"}


class FakeCtxBase:
    """The whole `JobCtx` surface, every method refusing. Override what your job uses.

    `JobCtx` is a Protocol over the surface both backends share, so a double must
    present that surface — not the three methods one job happens to call. Refusing
    rather than returning a default is the point: a job that starts calling `create`
    fails in the test that stands in for it, instead of silently getting `None`.
    """

    # Annotations, not properties: a subclass assigns these in `__init__`, and a
    # property with no setter would refuse that.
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
    """`statements: list[statement]`, expanded the way a loaded ontology expands it.

    For tests that build an `EntityType` by hand rather than loading one: the test-only
    `statement` kind's fields and key come from its fixture definition, so a test never
    restates them.
    """
    store = OntologyStore(dir_=Path(__file__).parent / "fixture_kinds")
    store.load()
    statement = store.inline_kinds["statement"]
    return FieldSpec(name="statements", type="set[statement]", fields=statement.fields, item_key=statement.key)


def assessment_uri(owner_uri: str, content: str) -> str:
    """The node uri of a statement with no `id`, on ``owner_uri``."""
    return inline_uri("statement", owner_uri, content)


# --- page invariants (docs/research/result-aggregation-audit.md §4) -------------------------


def _wire(page: object) -> dict[str, Wire]:
    """A ``find`` page as the wire carries it, whether a ``FindPage`` or its JSON."""
    if isinstance(page, dict):
        return page
    dump = getattr(page, "model_dump", None)
    assert dump is not None, f"not a page: {page!r}"
    data: dict[str, Wire] = dump(mode="json")
    return data


def assert_page_invariants(page: object, *, offset: int, limit: int, single_valued_facet: bool = False) -> None:
    """The relations between one ``find`` page's fields, whatever the query.

    ``offset`` is how many rows the pages before this one returned. Rows reach
    ``total + related``; the cursor is there exactly when rows remain; one row per entity;
    ``related`` counts the query's related rows over all its pages, so a page shows at most
    that many; facet counts describe ``total`` (they add up to it for a single-valued field
    unless ``truncated`` says values were cut).
    """
    data = _wire(page)
    items = maps(data.get("items", []))
    n = len(items)
    shown_related = sum(1 for row in items if row.get("match") == "related")
    # The agent wire leaves out a ``total`` that is the rows shown, and every ``related`` count (a2kay-6cwt.11).
    total = as_int(data["total"]) if "total" in data else n - shown_related
    related = as_int(data.get("related") or shown_related)
    reach = total + related
    assert n <= limit, f"{n} rows over limit {limit}"
    assert offset + n <= reach, f"offset {offset} + {n} rows > total {total} + related {related}"
    # The agent wire leaves out ``related``: a page with a cursor then cannot say how many related rows follow.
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
    """Follow ``call``'s cursor to the end; every page keeps the invariants and no entity
    appears twice across pages. ``call(cursor)`` returns one page. Returns every row."""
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


# --- reading untyped values: error details, frontmatter -------------------------------------------
# `AppError.details` and `Document.frontmatter` are `dict[str, object]`: what a key holds is not typed.
# These narrow one value to the shape the test expects, asserting it, so a wrong shape fails as an
# assertion naming the value instead of a TypeError two lines later.


def as_map(value: object) -> dict[str, object]:
    """``value``, asserted a mapping (a dict, or ruamel's ``CommentedMap``)."""
    assert isinstance(value, dict), f"expected a mapping, got {value!r}"
    return value


def as_list(value: object) -> list[object]:
    """``value``, asserted a list (a list, or ruamel's ``CommentedSeq``)."""
    assert isinstance(value, list), f"expected a list, got {value!r}"
    return value


def as_str(value: object) -> str:
    """``value``, asserted a string."""
    assert isinstance(value, str), f"expected a string, got {value!r}"
    return value


def maps(value: object) -> list[dict[str, object]]:
    """``value``, asserted a list of mappings: a ``findings`` list, a manifest's ``attachments``."""
    return [as_map(item) for item in as_list(value)]


def as_int(value: object) -> int:
    """``value``, asserted an int (a ``bool`` is not one)."""
    assert isinstance(value, int) and not isinstance(value, bool), f"expected an int, got {value!r}"
    return value


def dig(value: object, *path: str | int) -> object:
    """The value at ``path`` under ``value``: a string steps into a mapping, an int into a list."""
    for step in path:
        value = as_map(value)[step] if isinstance(step, str) else as_list(value)[step]
    return value
