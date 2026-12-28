"""JobContext — the in-process `ctx` a job's ``run(ctx)`` receives (ADR 0018/0019).

A thin synchronous facade over the wired routers, so a job calls
``ctx.create(...)`` / ``ctx.read(...)`` / ``ctx.llm.complete(...)`` without
touching a2kay internals. All writes go through the real EntityRouter, so
validation + activity logging are identical to interactive verbs. ``ctx.llm`` is
resolved lazily and only when the job declared ``needs: ["llm"]``.

An entity is addressed by ``ref`` (``type/id``), as on every surface (mcp-wire-v2 D11);
``create`` takes the Python-quirked ``type_``/``id_`` (``type``/``id`` shadow builtins;
see the glossary Contexts rule). :class:`JobContext` (direct) calls the async routers by
Python name. :class:`LoopbackCtx` forwards the same names to its :class:`SpokeClient`,
whose UDS implementation (:class:`~a2kay.services.jobs.spoke_client.SpokeClient`) maps
them onto the verbs' wire aliases (``type``/``id``) — the one place that quirk is bridged.
Both backends return the same models; ``tests/services/jobs/test_loopback_ctx.py`` pins it.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Protocol, cast, overload

from page_tsv import Page

from a2kay.core.calls.call_context import as_job
from a2kay.core.typed_errors import JobConfigError, NoProviderError
from a2kay.wire.models import (
    AttachmentResult,
    ChangeBatchResult,
    CreateBatchResult,
    CreateResult,
    DeleteResult,
    EdgeRow,
    EntityRead,
    FindBatchResult,
    FindPage,
    ReadBatchResult,
    SearchMode,
    SearchPage,
    SplitResult,
    WalkResult,
    WriteResult,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine, Mapping, Sequence

    from pydantic import BaseModel

    from a2kay.routers.entity import EntityRouter
    from a2kay.routers.graph import GraphRouter
    from a2kay.routers.meta import MetaRouter
    from a2kay.routers.search import SearchRouter
    from a2kay.services.llm import LLMAdapter

# Read refs: a ref string or a `{ref, ...}` mapping. Named here because the contexts' own `list` verb shadows the builtin
# inside their class bodies, where these annotations are read.
type _Refs = list[str | dict[str, object]]


def _run[T](awaitable: Awaitable[T], job: str) -> T:
    """Drive an async router method to completion from sync job code, as job ``job``.

    Typed `Awaitable` because `@audited` widens its wrapper's
    annotation to that; at runtime every one of them is still a coroutine, which is
    what `asyncio.run` requires. The call is the job's, never the CLI's: a job sees
    normal content only (entity-sensitivity D6).
    """
    with as_job(job):
        return asyncio.run(cast("Coroutine[object, object, T]", awaitable))


def _forward(verb: Callable[..., Awaitable[object]], kwargs: Mapping[str, object], job: str) -> object:
    """Run a router verb with the keyword arguments a job sent, as job ``job``: the job's kwargs are the verb's own, checked by it."""
    return _run(verb(**kwargs), job)


class _LazyConfig:
    """The job's configuration, built by its factory on the first read and the same object after."""

    def __init__(self, factory: Callable[[], BaseModel] | None) -> None:
        self._factory = factory
        self._value: BaseModel | None = None

    def get(self) -> BaseModel:
        if self._factory is None:
            msg = "this job did not declare needs=['config'] and a module-level __a2kay_config__"
            raise JobConfigError(msg)
        if self._value is None:
            self._value = self._factory()
        return self._value


class GraphFacade:
    def __init__(self, graph_router: GraphRouter, job: str = "direct") -> None:
        self._g = graph_router
        self._job = job

    def query(self, **kwargs: object) -> FindPage:
        """The structured graph read — `type`, `parent`, `backlinks_of`, `where`, `text`.

        The only `ctx.graph` call that returns a model rather than raw rows, because
        it is the one a job iterates: `.items` on a decoded dict is `dict.items`, the
        bound method, which is not iterable.
        """
        # `queries` answers a `FindBatchResult` (a job sending it reads `.results`); a plain query, a page.
        return cast("FindPage", _forward(self._g.query, kwargs, self._job))

    def backlinks(self, *, type_: str, id_: str, origin: str | None = None) -> list[dict[str, object]]:
        return _run(self._g.backlinks(type_=type_, id_=id_, origin=origin), self._job)

    def broken_refs(self) -> list[dict[str, object]]:
        return _run(self._g.broken_refs(), self._job)

    def walk(self, *, type_: str, id_: str, steps: int = 1) -> WalkResult:
        return _run(self._g.walk(type_=type_, id_=id_, steps=steps), self._job)

    def pending(self) -> list[dict[str, object]]:
        """The projection queue: rows of ``{uri}`` for every entity holding an attachment whose projection is pending."""
        return _run(self._g.pending(), self._job)

    def edges(self, *, edge_type: str, source_type: str | None = None, limit: int = 500, cursor: str | None = None) -> Page[EdgeRow]:
        """One page of edges of a type — the set read in place of a call per node."""
        return _run(self._g.edges(edge_type=edge_type, source_type=source_type, limit=limit, cursor=cursor), self._job)


class JobContext:
    """What a job sees. Sync wrappers over the async routers + the LLM adapter."""

    def __init__(
        self,
        *,
        entity_router: EntityRouter,
        graph_router: GraphRouter,
        meta_router: MetaRouter,
        search_router: SearchRouter | None = None,
        llm: LLMAdapter | None = None,
        config_factory: Callable[[], BaseModel] | None = None,
        job: str = "direct",
    ) -> None:
        self._entity = entity_router
        self._meta = meta_router
        self._search = search_router
        #: Whose calls these are: ``job:<job>`` in the audit log, normal visibility.
        self._job = job
        self.graph = GraphFacade(graph_router, job)
        self._llm = llm
        self._config = _LazyConfig(config_factory)

    # --- entity surface (delegates to EntityRouter — validated + logged) ----

    @overload
    def read(self, *, ref: str, section: str | None = None, aspect: str | None = None, outline: bool = False) -> EntityRead: ...
    @overload
    def read(self, *, refs: _Refs, section: str | None = None, aspect: str | None = None, outline: bool = False) -> ReadBatchResult: ...
    def read(
        self,
        *,
        ref: str | None = None,
        refs: _Refs | None = None,
        section: str | None = None,
        aspect: str | None = None,
        outline: bool = False,
    ) -> EntityRead | ReadBatchResult:
        """One entity, or with ``refs`` a :class:`ReadBatchResult` (a job reads ``.results``)."""
        sent = _read_args(ref, refs, section, aspect, outline=outline)
        return cast("EntityRead | ReadBatchResult", _forward(self._entity.read, sent, self._job))

    def list(self, *, type_: str, limit: int = 50, cursor: str | None = None) -> FindPage:
        """One page of a type's entities. A thin name over ``ctx.graph.query``.

        There is no `entity.list` verb behind this any more: `graph.query` answered the
        same question from the same index rows, with filters this signature does not
        offer, so the second verb was a narrower spelling of the first.
        """
        return self.graph.query(type_=type_, limit=limit, cursor=cursor)

    def create(self, **kwargs: object) -> CreateResult:
        # `create` answers a batch in another shape; a job sends one entity, so it gets a `CreateResult`.
        return cast("CreateResult", _forward(self._entity.create, kwargs, self._job))

    def update(self, **kwargs: object) -> WriteResult:
        return cast("WriteResult", _forward(self._entity.update, kwargs, self._job))

    def delete(self, **kwargs: object) -> DeleteResult:
        return cast("DeleteResult", _forward(self._entity.delete, kwargs, self._job))

    def attachment(self, *, ref: str, name: str | None = None) -> AttachmentResult:
        """One attachment's bytes, bounded by the attachment store cap (a job is not the wire)."""
        return _run(self._entity.attachment(ref=ref, name=name, bound="store"), self._job)

    def split(self, **kwargs: object) -> SplitResult:
        """Cut one recording into the conversations of its calls (ADR 0087), on the owner's answer `split`."""
        return cast("SplitResult", _forward(self._entity.split, kwargs, self._job))

    def write_distilled(self, **kwargs: object) -> WriteResult:
        return cast("WriteResult", _forward(self._entity.write_distilled, kwargs, self._job))

    def write_projection(self, **kwargs: object) -> WriteResult:
        """Write one attachment's projection beside it (ADR 0054); publishes no change event."""
        return cast("WriteResult", _forward(self._entity.write_projection, kwargs, self._job))

    def search(self, query: str, *, kinds: Sequence[str] | None = None, mode: SearchMode = "hybrid", limit: int = 8) -> SearchPage:
        """Ranked hits for ``query``, only of ``kinds`` when given; ``lex`` skips embeddings."""
        if self._search is None:
            msg = "this ctx was built without a search router"
            raise RuntimeError(msg)
        return _run(self._search.search(query=query, kinds=list(kinds) if kinds is not None else None, mode=mode, limit=limit), self._job)

    # --- llm ----------------------------------------------------------------

    @property
    def llm(self) -> LLMAdapter:
        if self._llm is None:
            msg = "this job did not declare needs=['llm'] or no provider is configured"
            raise NoProviderError(msg)
        return self._llm

    @property
    def config(self) -> BaseModel:
        """This job's validated configuration (``needs: ["config"]``), built on first use; local, never over the spoke."""
        return self._config.get()


# ---------------------------------------------------------------------------
# Loopback variant — same surface, spoke backend (a2kay-job-loopback / ADR-0029)
# ---------------------------------------------------------------------------


class SpokeClient(Protocol):
    """The transport slice :class:`LoopbackCtx` depends on (a2kay-owned).

    Implemented by :class:`~a2kay.services.jobs.spoke_client.SpokeClient`; a
    fake stands in for unit tests. ``invoke`` maps a canonical verb name +
    Python-name kwargs to a call over the internal spoke.
    """

    def invoke(self, name: str, /, **kwargs: object) -> object: ...


# Spoke verb → response model. Re-hydrating the decoded JSON into the same
# model ``JobContext`` returns keeps a job's ``run(ctx)`` byte-for-byte identical
# across both backends (e.g. ``ctx.read(...).fields["status"]`` works on either).
# Every entity verb is mapped, so `ctx.<verb>()` returns the same model whichever
# backend is behind it. A Page is mapped for the same reason: a job reads `.items`, and
# on a raw decoded dict that is `dict.items`, the bound method, which is not iterable.
# `graph_query` is the one `graph_*` verb here, because it is the one that returns a Page
# — the rest of `ctx.graph` hands back raw rows a job indexes by key.
_RESPONSE_MODELS: dict[str, type[BaseModel]] = {
    "entity_read": EntityRead,
    "graph_query": FindPage,
    "entity_create": CreateResult,
    "entity_update": WriteResult,
    "entity_delete": DeleteResult,
    "entity_split": SplitResult,
    "entity_attachment": AttachmentResult,
    "entity_write_distilled": WriteResult,
    "entity_write_projection": WriteResult,
    "graph_edges": Page[EdgeRow],
    "search_search": SearchPage,
}


_BATCH_MODELS: dict[str, type[BaseModel]] = {
    "graph_query": FindBatchResult,
    "entity_create": CreateBatchResult,
    "entity_update": ChangeBatchResult,
    "entity_delete": ChangeBatchResult,
    "entity_read": ReadBatchResult,
}


def _read_args(ref: str | None, refs: _Refs | None, section: str | None, aspect: str | None, *, outline: bool) -> dict[str, object]:
    """What a ctx ``read`` sends the verb, the same in both backends: the one ref or the refs, and the options said."""
    sent: dict[str, object] = {"ref": ref, "section": section} if refs is None else {"refs": refs, "section": section}
    if aspect is not None:
        sent["aspect"] = aspect
    if outline:
        sent["outline"] = True
    return sent


def _rehydrate(name: str, result: object) -> object:
    """The decoded spoke result as the model the in-process backend returns.

    Through JSON, not ``model(**result)``: a value the wire carries in its JSON form (an
    attachment's bytes, base64) is restored by the same codec that wrote it.
    """
    model = _RESPONSE_MODELS.get(name)
    # `items` answers every entity write with `results`, one entry per item, not the single call's shape.
    if name in _BATCH_MODELS and isinstance(result, dict) and "results" in result:
        model = _BATCH_MODELS[name]
    if model is not None and isinstance(result, dict):
        return model.model_validate_json(json.dumps(result))
    return result


class LoopbackGraphFacade:
    """``ctx.graph`` over the spoke — same surface as :class:`GraphFacade`."""

    def __init__(self, spoke: SpokeClient) -> None:
        self._spoke = spoke

    def query(self, **kwargs: object) -> FindPage:
        return cast("FindPage", _rehydrate("graph_query", self._spoke.invoke("graph_query", **kwargs)))

    def backlinks(self, *, type_: str, id_: str, origin: str | None = None) -> list[dict[str, object]]:
        return cast("list[dict[str, object]]", self._spoke.invoke("graph_backlinks", type_=type_, id_=id_, origin=origin))

    def broken_refs(self) -> list[dict[str, object]]:
        return cast("list[dict[str, object]]", self._spoke.invoke("graph_broken_refs"))

    def walk(self, *, type_: str, id_: str, steps: int = 1) -> object:
        return self._spoke.invoke("graph_walk", type_=type_, id_=id_, steps=steps)

    def pending(self) -> list[dict[str, object]]:
        """The projection queue over the spoke — same surface as :class:`GraphFacade`."""
        return cast("list[dict[str, object]]", self._spoke.invoke("graph_pending"))

    def edges(self, *, edge_type: str, source_type: str | None = None, limit: int = 500, cursor: str | None = None) -> Page[EdgeRow]:
        result = self._spoke.invoke("graph_edges", edge_type=edge_type, source_type=source_type, limit=limit, cursor=cursor)
        return cast("Page[EdgeRow]", _rehydrate("graph_edges", result))


class LoopbackCtx:
    """What a loopback job sees: the same surface as :class:`JobContext`, but each
    read/write invokes the matching canonical verb over a2kay's internal spoke
    (MCP over a Unix socket), so writes funnel back through the one single-writer
    core (no second DB open).

    The ctx passes the Python identity params ``type_``/``id_`` to the spoke
    unchanged; the UDS :class:`SpokeClient` maps them onto the verbs' wire aliases
    (``type``/``id``). ``invoke`` is synchronous (a sync facade over an async
    FastMCP client), matching v0.1 sync jobs. ``ctx.llm`` stays local to the
    subprocess: heavy compute does not loop back.
    """

    def __init__(self, *, spoke: SpokeClient, llm: LLMAdapter | None = None, config_factory: Callable[[], BaseModel] | None = None) -> None:
        self._spoke = spoke
        self.graph = LoopbackGraphFacade(spoke)
        self._llm = llm
        self._config = _LazyConfig(config_factory)

    def _call(self, verb_name: str, /, **kwargs: object) -> object:
        """Invoke `verb_name` over the spoke, rehydrated into its response model."""
        return _rehydrate(verb_name, self._spoke.invoke(verb_name, **kwargs))

    # --- entity surface (same signatures as JobContext) ---------------------

    @overload
    def read(self, *, ref: str, section: str | None = None, aspect: str | None = None, outline: bool = False) -> EntityRead: ...
    @overload
    def read(self, *, refs: _Refs, section: str | None = None, aspect: str | None = None, outline: bool = False) -> ReadBatchResult: ...
    def read(
        self,
        *,
        ref: str | None = None,
        refs: _Refs | None = None,
        section: str | None = None,
        aspect: str | None = None,
        outline: bool = False,
    ) -> EntityRead | ReadBatchResult:
        return cast("EntityRead | ReadBatchResult", self._call("entity_read", **_read_args(ref, refs, section, aspect, outline=outline)))

    def list(self, *, type_: str, limit: int = 50, cursor: str | None = None) -> FindPage:
        return self.graph.query(type_=type_, limit=limit, cursor=cursor)

    def create(self, **kwargs: object) -> CreateResult:
        return cast("CreateResult", self._call("entity_create", **kwargs))

    def update(self, **kwargs: object) -> WriteResult:
        return cast("WriteResult", self._call("entity_update", **kwargs))

    def delete(self, **kwargs: object) -> DeleteResult:
        return cast("DeleteResult", self._call("entity_delete", **kwargs))

    def attachment(self, *, ref: str, name: str | None = None) -> AttachmentResult:
        return cast("AttachmentResult", self._call("entity_attachment", ref=ref, name=name, bound="store"))

    def split(self, **kwargs: object) -> SplitResult:
        return cast("SplitResult", self._call("entity_split", **kwargs))

    def write_distilled(self, **kwargs: object) -> WriteResult:
        return cast("WriteResult", self._call("entity_write_distilled", **kwargs))

    def write_projection(self, **kwargs: object) -> WriteResult:
        return cast("WriteResult", self._call("entity_write_projection", **kwargs))

    def search(self, query: str, *, kinds: Sequence[str] | None = None, mode: SearchMode = "hybrid", limit: int = 8) -> SearchPage:
        return cast("SearchPage", self._call("search_search", query=query, kinds=kinds, mode=mode, limit=limit))

    # --- llm ----------------------------------------------------------------

    @property
    def llm(self) -> LLMAdapter:
        if self._llm is None:
            msg = "this job did not declare needs=['llm'] or no provider is configured"
            raise NoProviderError(msg)
        return self._llm

    @property
    def config(self) -> BaseModel:
        """This job's validated configuration (``needs: ["config"]``), built on first use; local, never over the spoke."""
        return self._config.get()


class GraphFacadeLike(Protocol):
    """``ctx.graph`` — the graph reads a job may make.

    Rows, not models: :class:`GraphFacade` returns what the router returned and
    :class:`LoopbackGraphFacade` returns what the spoke decoded, and the two agree on
    shape rather than type. ``query`` is the exception and is rehydrated, because a job
    iterates its ``.items``.
    """

    def query(self, **kwargs: object) -> FindPage: ...
    def backlinks(self, *, type_: str, id_: str, origin: str | None = ...) -> list[dict[str, object]]: ...
    def broken_refs(self) -> list[dict[str, object]]: ...
    def walk(self, *, type_: str, id_: str, steps: int = ...) -> object: ...
    def pending(self) -> list[dict[str, object]]: ...
    def edges(self, *, edge_type: str, source_type: str | None = ..., limit: int = ..., cursor: str | None = ...) -> Page[EdgeRow]: ...


class JobCtx(Protocol):
    """What a job's ``run(ctx, ...)`` is handed — the surface, not the backends.

    ``admin run_job`` builds a :class:`JobContext` in-process; a job spawned from a live
    ``serve`` gets a :class:`LoopbackCtx` that funnels the same calls back over the
    spoke. A job is written against what they share.

    A Protocol rather than ``JobContext | LoopbackCtx``. The union named the two
    implementations, which is the opposite of what a job depends on: it made the surface
    unspellable except by listing its backends, so a test double of the same surface was
    a type error no matter how faithful it was, and every job test paid a cast. AGENTS.md
    §2 — two backends behind one surface — is about the surface existing.

    ``llm`` is a property that RAISES unless the job declared ``needs: ["llm"]``, which
    is why it is read-only here: a job asks for it, it never supplies one.
    """

    @property
    def graph(self) -> GraphFacadeLike:
        """Read-only: a Protocol's read-WRITE attribute is invariant, so declaring this
        assignable would refuse `JobContext.graph: GraphFacade` for being a subtype."""
        ...

    def read(self, *, ref: str, section: str | None = ...) -> EntityRead: ...
    def list(self, *, type_: str, limit: int = ..., cursor: str | None = ...) -> FindPage: ...
    def create(self, **kwargs: object) -> CreateResult: ...
    def update(self, **kwargs: object) -> WriteResult: ...
    def delete(self, **kwargs: object) -> DeleteResult: ...
    def attachment(self, *, ref: str, name: str | None = ...) -> AttachmentResult: ...
    def write_distilled(self, **kwargs: object) -> WriteResult: ...
    def write_projection(self, **kwargs: object) -> WriteResult: ...
    def split(self, **kwargs: object) -> SplitResult: ...
    def search(self, query: str, *, kinds: Sequence[str] | None = ..., mode: SearchMode = ..., limit: int = ...) -> SearchPage: ...

    @property
    def llm(self) -> LLMAdapter: ...

    @property
    def config(self) -> BaseModel: ...


__all__ = ["GraphFacadeLike", "JobContext", "JobCtx", "LoopbackCtx"]
