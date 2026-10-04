"""LoopbackCtx: same job-facing surface as DirectCtx, backed by the spoke.

A job's ``run(ctx)`` must behave identically whether ``ctx`` drives the routers
in-process (DirectCtx) or funnels every call back over a2kit's internal spoke
(LoopbackCtx). These tests pin the contract with a fake spoke client (anything
with ``invoke(name, **kwargs)``): each ``ctx`` method maps to the right canonical
verb, and mapped results are re-hydrated into the same response models DirectCtx
returns, so ``.frontmatter["title"]`` and attribute access both keep working.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from a2kay.core.typed_errors import NoProviderError

if TYPE_CHECKING:
    from a2kay.services.llm import LLMAdapter

from a2kay.jobsdk.ctx import JobContext, LoopbackCtx
from a2kay.wire.models import CreateResult, EntityRead


class FakeSpoke:
    """Records invocations and returns canned decoded-JSON payloads."""

    def __init__(self, responses: dict[str, Any] | None = None) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._responses = responses or {}

    def invoke(self, name: str, **kwargs: Any) -> Any:
        self.calls.append((name, kwargs))
        return self._responses.get(name, {})


def test_read_maps_to_entity_read_and_rehydrates_model() -> None:
    payload = {
        "uri": "kay://entity/project/7",
        "type": "project",
        "id": "7",
        "path": "Projects/7-x/README.md",
        "frontmatter": {"title": "Seven", "status": "active"},
        "body": "hello",
        "version": "v1",
        "backlinks": [],
        "outgoing": [],
    }
    spoke = FakeSpoke({"entity_read": payload})
    ctx = LoopbackCtx(spoke=spoke)

    result = ctx.read(type_="project", id_="7")

    # The spoke posts to a2kit's api (HTTP) surface, which binds each verb param by
    # its Python name — the wire ``type``/``id`` aliases are honored only on MCP. So
    # the job's Python ``type_``/``id_`` are forwarded by Python name to the spoke.
    assert spoke.calls == [("entity_read", {"type_": "project", "id_": "7"})]
    # Re-hydrated to the same model DirectCtx returns: attribute access works...
    assert isinstance(result, EntityRead)
    assert result.body == "hello"
    # ...and frontmatter stays a dict (key access, not a namespace).
    assert result.frontmatter["title"] == "Seven"


def test_create_maps_to_entity_create_and_rehydrates() -> None:
    payload = {"uri": "kay://entity/project/9", "path": "Projects/9-n/README.md", "version": "v1", "emitted": []}
    spoke = FakeSpoke({"entity_create": payload})
    ctx = LoopbackCtx(spoke=spoke)

    result = ctx.create(type_="project", id_="9", slug="n", frontmatter={"title": "Nine"})

    name, kwargs = spoke.calls[0]
    assert name == "entity_create"
    assert kwargs == {"type_": "project", "id_": "9", "slug": "n", "frontmatter": {"title": "Nine"}}
    assert isinstance(result, CreateResult)
    assert result.uri.endswith("project/9")


def test_link_values_and_unresolved_mentions_rehydrate_to_the_direct_shape() -> None:
    """A link field reads as ``{ref, title}`` dicts, and a write's ``unresolved_mentions``
    are models, over the spoke as in-process (links-as-values D4/D7)."""
    links = [{"ref": "company/85", "title": "Acme"}, {"ref": None, "title": "Fabrikam"}]
    mention = {"text": "Acme", "candidates": [{"ref": "company/85", "title": "Acme"}, {"ref": "company/91", "title": "Acme"}]}
    read = {"uri": "kay://entity/person/1", "type": "person", "id": "1", "path": "p", "frontmatter": {"employer": links}}
    read |= {"body": "", "version": "v1", "backlinks": [], "outgoing": []}
    spoke = FakeSpoke(
        {
            "entity_read": read,
            "entity_update": {"uri": "kay://entity/person/1", "path": "p", "version": "v2", "unresolved_mentions": [mention]},
            "entity_create": {"uri": "kay://entity/note/n", "path": "n", "version": "v1", "unresolved_mentions": [mention]},
        },
    )
    ctx = LoopbackCtx(spoke=spoke)

    assert ctx.read(type_="person", id_="1").frontmatter["employer"] == links
    for result in (ctx.update(type_="person", id_="1", frontmatter={}), ctx.create(type_="note", frontmatter={})):
        (found,) = result.unresolved_mentions
        assert found.text == "Acme"
        assert [c.ref for c in found.candidates] == ["company/85", "company/91"]


def test_write_verbs_route_to_canonical_names() -> None:
    spoke = FakeSpoke(
        {
            "entity_update": {"uri": "kay://entity/project/1", "path": "p", "version": "v1"},
            "entity_delete": {"deleted": "kay://entity/project/1"},
            "entity_move": {"uri": "kay://entity/project/2", "old_path": "a", "new_path": "b"},
        },
    )
    ctx = LoopbackCtx(spoke=spoke)

    ctx.update(type_="project", id_="1", frontmatter={"x": 1})
    ctx.delete(type_="project", id_="1")
    ctx.move(type_="project", id_="1", new_parent="2")

    routed = [name for name, _ in spoke.calls]
    assert routed == ["entity_update", "entity_delete", "entity_move"]


def test_write_distilled_routes_to_canonical_verb() -> None:
    spoke = FakeSpoke({"entity_write_distilled": {"uri": "kay://entity/profile/me", "path": "Profile/me.distilled.md", "version": "v1"}})
    ctx = LoopbackCtx(spoke=spoke)

    ctx.write_distilled(type_="profile", id_="me", body="distilled")

    name, kwargs = spoke.calls[0]
    assert name == "entity_write_distilled"
    assert kwargs == {"type_": "profile", "id_": "me", "body": "distilled"}


def test_jobcontext_write_distilled_delegates_to_entity_router() -> None:
    class FakeEntity:
        def __init__(self) -> None:
            self.calls: list[dict[str, Any]] = []

        async def write_distilled(self, **kwargs: Any) -> dict[str, Any]:
            self.calls.append(kwargs)
            return {"path": "Profile/me.distilled.md"}

    entity = FakeEntity()
    ctx = JobContext(entity_router=entity, graph_router=object(), meta_router=object())  # type: ignore[arg-type]

    ctx.write_distilled(type_="profile", id_="me", body="distilled")

    assert entity.calls == [{"type_": "profile", "id_": "me", "body": "distilled"}]


def test_write_context_overlay_routes_to_canonical_verb() -> None:
    spoke = FakeSpoke({"meta_write_context_overlay": {"path": ".a2kay/context.distilled.md", "version": "v1"}})
    ctx = LoopbackCtx(spoke=spoke)

    ctx.write_context_overlay(body="active context")

    name, kwargs = spoke.calls[0]
    assert name == "meta_write_context_overlay"
    assert kwargs == {"body": "active context"}


def test_jobcontext_write_context_overlay_delegates_to_meta_router() -> None:
    class FakeMeta:
        def __init__(self) -> None:
            self.calls: list[dict[str, Any]] = []

        async def write_context_overlay(self, **kwargs: Any) -> dict[str, Any]:
            self.calls.append(kwargs)
            return {"path": ".a2kay/context.distilled.md"}

    meta = FakeMeta()
    ctx = JobContext(entity_router=object(), graph_router=object(), meta_router=meta)  # type: ignore[arg-type]

    ctx.write_context_overlay(body="active context")

    assert meta.calls == [{"body": "active context"}]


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


def test_list_rehydrates_a_page_so_dot_items_is_the_list() -> None:
    """`ctx.list(...).items` must be the rows, over the spoke as much as in-process.

    The Page-returning verb was once missing from the rehydration map, so the spoke
    handed back the raw decoded dict and `.items` resolved to `dict.items` — the bound
    method, which is not iterable. Both bundled jobs that sample recent entities
    (`bootstrap/jobs/intro_regen.py`, `profile_regen.py`) read `.items`, and both are
    schedule-driven, so the spoke is the only path they run in.

    `ctx.list` reaches `graph_query` now: the `entity.list` verb it used to call was a
    narrower spelling of the same index query (a2kay-641.5).
    """
    payload = {
        "items": [
            {"uri": "kay://entity/note/a", "type": "note", "id": "a", "title": "Alpha", "path": "Notes/a.md"},
            {"uri": "kay://entity/note/b", "type": "note", "id": "b", "title": "Beta", "path": "Notes/b.md"},
        ],
        "next_cursor": None,
    }
    spoke = FakeSpoke({"graph_query": payload})
    ctx = LoopbackCtx(spoke=spoke)

    page = ctx.list(type_="note", limit=15)

    assert spoke.calls == [("graph_query", {"type_": "note", "limit": 15, "cursor": None})]
    assert [getattr(row, "title", None) for row in page.items] == ["Alpha", "Beta"]
    assert page.next_cursor is None
