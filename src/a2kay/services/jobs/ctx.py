"""JobContext — the in-process `ctx` a job's ``run(ctx)`` receives (ADR 0018/0019).

A thin synchronous facade over the wired routers, so a job calls
``ctx.create(...)`` / ``ctx.read(...)`` / ``ctx.llm.complete(...)`` without
touching a2kay internals. All writes go through the real EntityRouter, so
validation + activity logging are identical to interactive verbs. ``ctx.llm`` is
resolved lazily and only when the job declared ``needs: ["llm"]``.

A job's ``ctx`` code is Python, so it uses the Python-quirked identity params
``type_``/``id_`` (``type``/``id`` shadow builtins; see the glossary Contexts
rule). Both backends bind by Python name: :class:`JobContext` (direct) calls the
async routers whose classifier param is ``type_``/``id_``, and :class:`LoopbackCtx`
posts ``type_``/``id_`` to a2kit's internal ``api`` (HTTP) spoke, which binds each
verb param by its Python name (the wire ``Field(alias="type")`` is honored only on
the agent-facing MCP surface, not on this internal transport).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, Protocol

from a2kay.core.typed_errors import NoProviderError
from a2kay.routers.responses import (
    CreateResult,
    DeleteResult,
    EntityRead,
    MoveResult,
    WriteResult,
)

if TYPE_CHECKING:
    from a2kay.routers.entity import EntityRouter
    from a2kay.routers.graph import GraphRouter
    from a2kay.routers.meta import MetaRouter
    from a2kay.services.llm.base import LLMAdapter


def _run(coro: Any) -> Any:
    """Drive an async router method to completion from sync job code."""
    return asyncio.run(coro)


class GraphFacade:
    def __init__(self, graph_router: GraphRouter) -> None:
        self._g = graph_router

    def backlinks(self, *, type_: str, id_: str, origin: str | None = None) -> Any:
        return _run(self._g.backlinks(type_=type_, id_=id_, origin=origin))

    def broken_refs(self) -> Any:
        return _run(self._g.broken_refs())

    def walk(self, *, type_: str, id_: str, steps: int = 1) -> Any:
        return _run(self._g.walk(type_=type_, id_=id_, steps=steps))

    def pending(self) -> Any:
        """The projection queue: rows of ``{uri}`` for every pending entity (D4)."""
        return _run(self._g.pending())


class JobContext:
    """What a job sees. Sync wrappers over the async routers + the LLM adapter."""

    def __init__(
        self,
        *,
        entity_router: EntityRouter,
        graph_router: GraphRouter,
        meta_router: MetaRouter,
        llm: LLMAdapter | None = None,
    ) -> None:
        self._entity = entity_router
        self._meta = meta_router
        self.graph = GraphFacade(graph_router)
        self._llm = llm

    # --- entity surface (delegates to EntityRouter — validated + logged) ----

    def read(self, *, type_: str, id_: str) -> Any:
        return _run(self._entity.read(type_=type_, id_=id_))

    def list(self, *, type_: str, limit: int = 50, cursor: str | None = None) -> Any:
        return _run(self._entity.list_(type_=type_, limit=limit, cursor=cursor))

    def create(self, **kwargs: Any) -> Any:
        return _run(self._entity.create(**kwargs))

    def update(self, **kwargs: Any) -> Any:
        return _run(self._entity.update(**kwargs))

    def delete(self, **kwargs: Any) -> Any:
        return _run(self._entity.delete(**kwargs))

    def move(self, **kwargs: Any) -> Any:
        return _run(self._entity.move(**kwargs))

    def write_distilled(self, **kwargs: Any) -> Any:
        return _run(self._entity.write_distilled(**kwargs))

    def write_context_overlay(self, **kwargs: Any) -> Any:
        return _run(self._meta.write_context_overlay(**kwargs))

    # --- llm ----------------------------------------------------------------

    @property
    def llm(self) -> LLMAdapter:
        if self._llm is None:
            raise NoProviderError("this job did not declare needs=['llm'] or no provider is configured")
        return self._llm


# ---------------------------------------------------------------------------
# Loopback variant — same surface, spoke backend (a2kay-job-loopback / ADR-0029)
# ---------------------------------------------------------------------------


class SpokeClient(Protocol):
    """The slice of ``a2kit.spoke.SpokeClient`` LoopbackCtx depends on."""

    def invoke(self, name: str, **kwargs: Any) -> Any: ...


# Canonical verb → response model. Re-hydrating the decoded JSON into the same
# model ``JobContext`` returns keeps a job's ``run(ctx)`` byte-for-byte identical
# across both backends (e.g. ``ctx.read(...).frontmatter["title"]`` still works).
# Unmapped verbs (``entity_list_``, every ``graph_*``) return the decoded result
# as-is — their list/Page shapes carry no attribute contract a job relies on.
_RESPONSE_MODELS: dict[str, Any] = {
    "entity_read": EntityRead,
    "entity_create": CreateResult,
    "entity_update": WriteResult,
    "entity_delete": DeleteResult,
    "entity_move": MoveResult,
}


def _rehydrate(name: str, result: Any) -> Any:
    model = _RESPONSE_MODELS.get(name)
    if model is not None and isinstance(result, dict):
        return model(**result)
    return result


class LoopbackGraphFacade:
    """``ctx.graph`` over the spoke — same surface as :class:`GraphFacade`."""

    def __init__(self, spoke: SpokeClient) -> None:
        self._spoke = spoke

    def backlinks(self, *, type_: str, id_: str, origin: str | None = None) -> Any:
        return self._spoke.invoke("graph_backlinks", type_=type_, id_=id_, origin=origin)

    def broken_refs(self) -> Any:
        return self._spoke.invoke("graph_broken_refs")

    def walk(self, *, type_: str, id_: str, steps: int = 1) -> Any:
        return self._spoke.invoke("graph_walk", type_=type_, id_=id_, steps=steps)

    def pending(self) -> Any:
        """The projection queue over the spoke — same surface as :class:`GraphFacade`."""
        return self._spoke.invoke("graph_pending")


class LoopbackCtx:
    """What a loopback job sees: the same surface as :class:`JobContext`, but each
    read/write invokes the matching canonical verb over a2kit's internal spoke,
    so writes funnel back through the one single-writer core (no second DB open).

    The spoke posts to a2kit's ``api`` (HTTP) surface, which binds each verb param
    by its **Python** name — the ``Field(alias="type")`` OKF alias is honored only
    on the agent-facing MCP surface, not on this internal transport. So the Python
    identity params ``type_``/``id_`` are passed to the spoke by their Python name,
    exactly as :class:`JobContext` does for the direct Python routers.

    ``invoke`` is synchronous (httpx.Client), which matches v0.1 sync jobs — no
    ``asyncio.run`` wrapping (unlike JobContext, which drives the async routers).
    ``ctx.llm`` stays local to the subprocess: heavy compute does not loop back.
    """

    def __init__(self, *, spoke: SpokeClient, llm: LLMAdapter | None = None) -> None:
        self._spoke = spoke
        self.graph = LoopbackGraphFacade(spoke)
        self._llm = llm

    def _call(self, name: str, **kwargs: Any) -> Any:
        return _rehydrate(name, self._spoke.invoke(name, **kwargs))

    # --- entity surface (same signatures as JobContext) ---------------------

    def read(self, *, type_: str, id_: str) -> Any:
        return self._call("entity_read", type_=type_, id_=id_)

    def list(self, *, type_: str, limit: int = 50, cursor: str | None = None) -> Any:
        return self._call("entity_list_", type_=type_, limit=limit, cursor=cursor)

    def create(self, **kwargs: Any) -> Any:
        return self._call("entity_create", **kwargs)

    def update(self, **kwargs: Any) -> Any:
        return self._call("entity_update", **kwargs)

    def delete(self, **kwargs: Any) -> Any:
        return self._call("entity_delete", **kwargs)

    def move(self, **kwargs: Any) -> Any:
        return self._call("entity_move", **kwargs)

    def write_distilled(self, **kwargs: Any) -> Any:
        return self._call("entity_write_distilled", **kwargs)

    def write_context_overlay(self, **kwargs: Any) -> Any:
        return self._call("meta_write_context_overlay", **kwargs)

    # --- llm ----------------------------------------------------------------

    @property
    def llm(self) -> LLMAdapter:
        if self._llm is None:
            raise NoProviderError("this job did not declare needs=['llm'] or no provider is configured")
        return self._llm


__all__ = ["JobContext", "LoopbackCtx"]
