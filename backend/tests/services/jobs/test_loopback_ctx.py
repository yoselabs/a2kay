"""LoopbackCtx: same job-facing surface as JobContext, backed by the spoke.

A job's ``run(ctx)`` must behave identically whether ``ctx`` drives the routers
in-process (JobContext) or funnels every call back over a2kay's internal spoke
(LoopbackCtx). These tests pin the contract with a fake spoke client (anything
with ``invoke(name, **kwargs)``): each ``ctx`` method maps to the right canonical
verb, and every result is re-hydrated into the same response model JobContext
returns, so ``.fields["status"]`` and attribute access both keep working.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from a2kay.core.typed_errors import JobConfigError, NoProviderError

if TYPE_CHECKING:
    from collections.abc import Callable

    from pydantic import BaseModel

    from a2kay.jobsdk.ctx import JobCtx
    from a2kay.services.llm import LLMAdapter

from a2kay.jobsdk.ctx import JobContext, LoopbackCtx
from a2kay.wire.models import (
    AttachmentInfo,
    AttachmentResult,
    ChangeBatchResult,
    CreateBatchResult,
    CreateResult,
    DeleteResult,
    EntityMeta,
    EntityRead,
    EntityRow,
    FindBatchResult,
    FindPage,
    ItemRefusal,
    LinkRead,
    LinkRow,
    ReadBatchResult,
    RefTitle,
    SearchHit,
    SearchPage,
    SplitResult,
    UnresolvedMention,
    WriteResult,
)


class FakeSpoke:
    """Records invocations and returns canned decoded-JSON payloads."""

    def __init__(self, responses: dict[str, object] | None = None) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []
        self._responses = responses or {}

    def invoke(self, name: str, /, **kwargs: object) -> object:
        self.calls.append((name, kwargs))
        return self._responses.get(name, {})


def test_read_maps_to_entity_read_and_rehydrates_model() -> None:
    payload = {
        "ref": "project/7",
        "type": "project",
        "id": "7",
        "title": "Seven",
        "fields": {"status": "active"},
        "body": "hello",
        "meta": {"version": "v1"},
        "links": [],
    }
    spoke = FakeSpoke({"entity_read": payload})
    ctx = LoopbackCtx(spoke=spoke)

    result = ctx.read(ref="project/7")

    # The job's Python names are forwarded verbatim; the UDS SpokeClient maps any
    # Python-quirked ones (``type_``/``id_``) onto the wire aliases.
    assert spoke.calls == [("entity_read", {"ref": "project/7", "section": None})]
    # Re-hydrated to the same model JobContext returns: attribute access works...
    assert isinstance(result, EntityRead)
    assert result.body == "hello"
    assert result.meta.version == "v1"
    # ...and fields stays a dict (key access, not a namespace).
    assert result.fields["status"] == "active"


def test_create_maps_to_entity_create_and_rehydrates() -> None:
    payload = {"ref": "project/9", "version": "v1", "emitted": []}
    spoke = FakeSpoke({"entity_create": payload})
    ctx = LoopbackCtx(spoke=spoke)

    result = ctx.create(type_="project", id_="9", title="Nine", fields={"status": "active"})

    name, kwargs = spoke.calls[0]
    assert name == "entity_create"
    assert kwargs == {"type_": "project", "id_": "9", "title": "Nine", "fields": {"status": "active"}}
    assert isinstance(result, CreateResult)
    assert result.ref == "project/9"


def test_link_values_and_unresolved_mentions_rehydrate_to_the_direct_shape() -> None:
    """A link field reads as ``{ref, title}`` dicts, and a write's ``unresolved_mentions``
    are models, over the spoke as in-process (links-as-values D4/D7)."""
    links = [{"ref": "org/85", "title": "Acme"}, {"ref": None, "title": "Fabrikam"}]
    mention = {"text": "Acme", "candidates": [{"ref": "org/85", "title": "Acme"}, {"ref": "org/91", "title": "Acme"}]}
    read = {"ref": "person/1", "type": "person", "id": "1", "title": "Robin Vale", "fields": {"employer": links}}
    read |= {"body": "", "meta": {"version": "v1"}, "links": []}
    spoke = FakeSpoke(
        {
            "entity_read": read,
            "entity_update": {"ref": "person/1", "version": "v2", "unresolved_mentions": [mention]},
            "entity_create": {"ref": "note/n", "version": "v1", "unresolved_mentions": [mention]},
        },
    )
    ctx = LoopbackCtx(spoke=spoke)

    assert ctx.read(ref="person/1").fields["employer"] == links
    for result in (ctx.update(ref="person/1", version="v1", fields={}), ctx.create(type_="note", title="N", fields={})):
        (found,) = result.unresolved_mentions
        assert found.text == "Acme"
        assert [c.ref for c in found.candidates] == ["org/85", "org/91"]


@pytest.mark.parametrize(
    ("call", "spoke_name", "response", "sent"),
    [
        # A job is not the wire: its attachment read is bounded by the store cap (design D11).
        pytest.param(
            lambda ctx: ctx.attachment(ref="project/1", name="a.pdf"),
            "entity_attachment",
            {"ref": "project/1", "name": "a.pdf"},
            {"ref": "project/1", "name": "a.pdf", "bound": "store"},
            id="attachment-bounded-by-the-store",
        ),
        pytest.param(
            lambda ctx: ctx.write_distilled(ref="profile/me", body="distilled"),
            "entity_write_distilled",
            {"ref": "profile/me", "version": "v1"},
            {"ref": "profile/me", "body": "distilled"},
            id="write-distilled",
        ),
    ],
)
def test_a_verb_routes_to_its_canonical_spoke_name(
    call: Callable[[LoopbackCtx], object], spoke_name: str, response: dict[str, object], sent: dict[str, object]
) -> None:
    spoke = FakeSpoke({spoke_name: response})

    call(LoopbackCtx(spoke=spoke))

    assert spoke.calls == [(spoke_name, sent)]


def test_graph_facade_routes_to_graph_verbs() -> None:
    spoke = FakeSpoke({"graph_backlinks": [], "graph_walk": {"nodes": [], "edges": []}})
    ctx = LoopbackCtx(spoke=spoke)

    ctx.graph.backlinks(type_="project", id_="1")
    ctx.graph.walk(type_="project", id_="1", steps=2)
    ctx.graph.broken_refs()

    routed = [name for name, _ in spoke.calls]
    assert routed == ["graph_backlinks", "graph_walk", "graph_broken_refs"]
    # kwargs are forwarded verbatim.
    assert spoke.calls[0][1] == {"type_": "project", "id_": "1", "origin": None}
    assert spoke.calls[1][1] == {"type_": "project", "id_": "1", "steps": 2}


def test_llm_is_local_and_unaffected_by_the_spoke() -> None:
    sentinel = cast("LLMAdapter", object())  # ctx never touches it; it must arrive unchanged
    spoke = FakeSpoke()
    ctx = LoopbackCtx(spoke=spoke, llm=sentinel)

    assert ctx.llm is sentinel
    assert spoke.calls == []  # resolving llm never touches the spoke


def test_llm_absent_raises_no_provider() -> None:
    ctx = LoopbackCtx(spoke=FakeSpoke())
    try:
        _ = ctx.llm
    except NoProviderError:
        return
    msg = "expected NoProviderError when no llm was wired"
    raise AssertionError(msg)


def test_config_is_local_lazy_and_the_same_object_on_every_read() -> None:
    built: list[int] = []

    def factory() -> BaseModel:
        built.append(1)
        return cast("BaseModel", object())

    spoke = FakeSpoke()
    ctx = LoopbackCtx(spoke=spoke, config_factory=factory)
    assert built == []  # nothing is read until a job asks
    assert ctx.config is ctx.config
    assert built == [1]
    assert spoke.calls == []  # configuration never touches the spoke


def test_config_absent_is_refused_the_same_way_on_both_backends() -> None:
    direct = JobContext(entity_router=object(), graph_router=object(), meta_router=object())  # type: ignore[arg-type]
    for ctx in (direct, LoopbackCtx(spoke=FakeSpoke())):
        with pytest.raises(JobConfigError, match="needs"):
            _ = ctx.config


def test_list_rehydrates_a_page_so_dot_items_is_the_list() -> None:
    """`ctx.list(...).items` must be the rows, over the spoke as much as in-process.

    The Page-returning verb was once missing from the rehydration map, so the spoke
    handed back the raw decoded dict and `.items` resolved to `dict.items` — the bound
    method, which is not iterable. Every job iterating `.items` must get the same
    rows whether it runs in process or through the spoke.

    `ctx.list` reaches `graph_query` now: the `entity.list` verb it used to call was a
    narrower spelling of the same index query (a2kay-641.5).
    """
    payload = {
        "items": [
            {"ref": "note/a", "type": "note", "id": "a", "title": "Alpha"},
            {"ref": "note/b", "type": "note", "id": "b", "title": "Beta"},
        ],
        "next_cursor": None,
        "total": 2,
    }
    spoke = FakeSpoke({"graph_query": payload})
    ctx = LoopbackCtx(spoke=spoke)

    page = ctx.list(type_="note", limit=15)

    assert spoke.calls == [("graph_query", {"type_": "note", "limit": 15, "cursor": None})]
    assert isinstance(page, FindPage)
    assert [row.title for row in page.items] == ["Alpha", "Beta"]
    assert page.next_cursor is None
    # A job pages by the count the agent wire leaves out of a complete page (a2kay-6cwt.11): the spoke keeps it.
    assert page.total == 2


# --- both backends return the same models (mcp-wire-v2 task 4.1) -----------------

_READ = EntityRead(
    ref="assessment/c1",
    type="assessment",
    id="c1",
    title="Acme ships in Q3",
    ancestors=[RefTitle(ref="project/7", title="Zephyr")],
    fields={"status": "open", "owner": {"ref": "person/robin-vale", "title": "Robin Vale"}},
    body="Body.\n",
    meta=EntityMeta(
        created="2026-01-02T03:04:05Z",
        version="v3",
        attachments=[AttachmentInfo(name="a.bin", media_type="application/octet-stream", size=4, role="source")],
    ),
    links=[LinkRow(ref="document/d1", title="Contoso deck", edge="supports", dir="in")],
)
# No row sends its type or id (the ref says both), but a compact row of a text query, which keeps its type.
_PAGE = FindPage(
    items=[
        EntityRow(ref="note/a", title="Alpha", when="2026-10-09"),
        EntityRow(ref="note/b", title="Beta", status="open"),
        EntityRow(ref="note/d", type="", title="Delta", status="open"),
        EntityRow(ref="note/c", type="note", title="Gamma", match="text", missing=["tide"]),
    ],
    next_cursor="c2",
    total=5,
)
_MENTION = UnresolvedMention(text="Acme", candidates=[LinkRead(ref="org/85", title="Acme")])
_CREATE = CreateResult(ref="note/n", version="v1", warnings=["w"], unresolved_mentions=[_MENTION], emitted=["task/t1"])
_WRITE = WriteResult(ref="note/n", version="v2", changed=False)
_DELETE = DeleteResult(ref="note/n", dangling_referrers=["task/t1"])
# The batch shapes: `items` answers with `results`, one entry per item (a result or a refusal).
_REFUSED = ItemRefusal(code="version_conflict", message="stale", hint="retry", details={"current": {"ref": "note/n"}})
_CREATE_ITEMS = CreateBatchResult(results=[_CREATE, _REFUSED])
_WRITE_ITEMS = ChangeBatchResult(results=[_WRITE, _REFUSED])
_DELETE_ITEMS = ChangeBatchResult(results=[_DELETE, _REFUSED])
_REFS = ReadBatchResult(results=[_READ, _REFUSED])
_QUERIES = FindBatchResult(results=[_PAGE, FindPage(items=[], total=0, semantic="off"), _REFUSED])
# Not valid UTF-8 and not ASCII: the bytes only survive the spoke if they travel as base64.
_ATTACHMENT = AttachmentResult(ref="assessment/c1", name="a.bin", media_type="application/octet-stream", size=4, bytes=b"\x00\xff\xfe\x80")
_DISTILLED = WriteResult(ref="profile/me", version="v4")
_SEARCH = SearchPage(
    items=[SearchHit(ref="note/a", type="note", title="Alpha", snippet="…alpha…", score=0.5, match="text", hits=2)], total=1
)


class _FakeRouter:
    """Every router a JobContext wraps, answering each verb with its canned model."""

    async def read(self, **sent: object) -> EntityRead | ReadBatchResult:
        return _REFS if "refs" in sent else _READ

    async def create(self, **sent: object) -> CreateResult | CreateBatchResult:
        return _CREATE_ITEMS if "items" in sent else _CREATE

    async def update(self, **sent: object) -> WriteResult | ChangeBatchResult:
        return _WRITE_ITEMS if "items" in sent else _WRITE

    async def delete(self, **sent: object) -> DeleteResult | ChangeBatchResult:
        return _DELETE_ITEMS if "items" in sent else _DELETE

    async def attachment(self, **_: object) -> AttachmentResult:
        return _ATTACHMENT

    async def write_distilled(self, **_: object) -> WriteResult:
        return _DISTILLED

    async def query(self, **sent: object) -> FindPage | FindBatchResult:
        return _QUERIES if "queries" in sent else _PAGE

    async def search(self, **_: object) -> SearchPage:
        return _SEARCH


_CASES: list[tuple[str, str, BaseModel, Callable[[JobCtx], object]]] = [
    ("read", "entity_read", _READ, lambda ctx: ctx.read(ref="assessment/c1")),
    (
        "read refs",
        "entity_read",
        _REFS,
        lambda ctx: cast("JobContext | LoopbackCtx", ctx).read(refs=["assessment/c1", {"ref": "note/n", "section": "plan"}]),
    ),
    ("list", "graph_query", _PAGE, lambda ctx: ctx.list(type_="note")),
    ("graph.query", "graph_query", _PAGE, lambda ctx: ctx.graph.query(type_="note", where={"status": "open"})),
    ("create", "entity_create", _CREATE, lambda ctx: ctx.create(type_="note", title="N")),
    ("update", "entity_update", _WRITE, lambda ctx: ctx.update(ref="note/n", version="v1", fields={"x": 1})),
    ("delete", "entity_delete", _DELETE, lambda ctx: ctx.delete(ref="note/n")),
    ("find queries", "graph_query", _QUERIES, lambda ctx: ctx.graph.query(queries=[{"text": "tide"}, {"text": "volcano"}])),
    ("create items", "entity_create", _CREATE_ITEMS, lambda ctx: ctx.create(items=[{"type": "note", "title": "N"}])),
    ("update items", "entity_update", _WRITE_ITEMS, lambda ctx: ctx.update(items=[{"ref": "note/n", "version": "v1"}])),
    ("delete items", "entity_delete", _DELETE_ITEMS, lambda ctx: ctx.delete(items=[{"ref": "note/n"}])),
    ("attachment", "entity_attachment", _ATTACHMENT, lambda ctx: ctx.attachment(ref="assessment/c1", name="a.bin")),
    ("write_distilled", "entity_write_distilled", _DISTILLED, lambda ctx: ctx.write_distilled(ref="profile/me", body="d")),
    ("search", "search_search", _SEARCH, lambda ctx: ctx.search("alpha")),
]


@pytest.mark.parametrize(("verb", "spoke_name", "model", "call"), _CASES, ids=[c[0] for c in _CASES])
def test_both_backends_return_the_same_model(verb: str, spoke_name: str, model: BaseModel, call: Callable[[JobCtx], object]) -> None:
    """Every ctx verb returns the same model type, equal field for field, in-process and over the spoke.

    The spoke payload is the model's JSON form — what the spoke's wire carries — so this
    is the round trip a loopback job sees (AGENTS.md §2: two backends behind one surface
    return the same types).
    """
    router = _FakeRouter()
    direct = JobContext(entity_router=router, graph_router=router, meta_router=object(), search_router=router)  # type: ignore[arg-type]
    spoke = FakeSpoke({spoke_name: model.model_dump(mode="json")})
    loopback = LoopbackCtx(spoke=spoke)

    in_process = call(direct)
    over_spoke = call(loopback)

    assert [name for name, _ in spoke.calls] == [spoke_name], verb
    assert type(in_process) is type(model)
    assert type(over_spoke) is type(in_process)
    assert over_spoke == in_process


def test_a_row_and_a_read_the_wire_sent_without_type_and_id_get_them_back_from_the_ref() -> None:
    """Jobs read ``row.type`` and ``read.id``; over the spoke the wire leaves both to the ref (a2kay-rded)."""
    read = {"ref": "project/7", "title": "Seven", "fields": {"status": "scoping"}, "body": "", "meta": {"version": "v1"}}
    page = {
        "items": [
            {
                "ref": "decision/2",
                "title": "Cache",
                "when": "2026-07-14",
                "related": [{"ref": "assessment/5", "edge": "evidence", "dir": "out"}],
            },
            {"ref": "statement/1#statement-000", "derived_from": "org/1"},
        ],
        "total": 2,
    }
    ctx = LoopbackCtx(spoke=FakeSpoke({"entity_read": read, "graph_query": page}))

    got = ctx.read(ref="project/7")
    rows = ctx.list(type_="decision").items

    assert (got.type, got.id) == ("project", "7")
    assert [(r.type, r.id) for r in rows] == [("decision", "2"), ("statement", "1#statement-000")]
    assert rows[0].related is not None
    assert rows[0].related[0].type == "assessment"
    assert FindPage.model_validate(page).model_dump(mode="json") == page  # and sends none of it again


def test_split_maps_to_entity_split_and_rehydrates() -> None:
    payload = {"ref": "conversation/a", "version": "v2", "changed": True, "parts": ["conversation/a", "conversation/b"]}
    spoke = FakeSpoke({"entity_split": payload})
    ctx = LoopbackCtx(spoke=spoke)

    result = ctx.split(ref="conversation/a", version="v1", parts=[{"title": "A"}, {"at": "00:10:00", "title": "B"}])

    assert spoke.calls == [
        ("entity_split", {"ref": "conversation/a", "version": "v1", "parts": [{"title": "A"}, {"at": "00:10:00", "title": "B"}]})
    ]
    assert isinstance(result, SplitResult)
    assert result.parts == ["conversation/a", "conversation/b"]
