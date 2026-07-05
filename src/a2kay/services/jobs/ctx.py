"""JobContext — the in-process `ctx` a job's ``run(ctx)`` receives (ADR 0018/0019).

A thin synchronous facade over the wired routers, so a job calls
``ctx.create(...)`` / ``ctx.read(...)`` / ``ctx.llm.complete(...)`` without
touching a2kay internals. All writes go through the real EntityRouter, so
validation + activity logging are identical to interactive verbs. ``ctx.llm`` is
resolved lazily and only when the job declared ``needs: ["llm"]``.

Job-authoring vocabulary is OKF (`type=`): a job writes ``ctx.create(type="project", …)``
regardless of backend. The two backends bridge that keyword differently — the
loopback spoke IS the wire (which expects ``type``), while the direct routers are
Python methods whose classifier param is ``entity_type`` (``type`` being a builtin,
exposed on the wire only via a ``Field(alias="type")``). So :class:`JobContext`
(direct) translates ``type``→``entity_type`` at the Python-call boundary, and
:class:`LoopbackCtx` passes ``type`` to the spoke unchanged.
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


def _to_python_kwargs(kwargs: dict[str, Any]) -> dict[str, Any]:
    """Translate the OKF job-authoring keyword ``type`` to the Python param ``entity_type``.

    Direct-backend routers are Python methods whose classifier param is
    ``entity_type``; the ``type`` alias is honored only on the wire. A job author
    always writes ``type=`` (OKF), so the direct facade remaps it here.
    """
    if "type" not in kwargs:
        return kwargs
    out = dict(kwargs)
    out["entity_type"] = out.pop("type")
    return out


class GraphFacade:
    def __init__(self, graph_router: GraphRouter) -> None:
        self._g = graph_router

    def backlinks(self, *, type: str, id: str, origin: str | None = None) -> Any:
        return _run(self._g.backlinks(entity_type=type, id=id, origin=origin))

    def broken_refs(self) -> Any:
        return _run(self._g.broken_refs())

    def walk(self, *, type: str, id: str, steps: int = 1) -> Any:
        return _run(self._g.walk(entity_type=type, id=id, steps=steps))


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

    def read(self, *, type: str, id: str) -> Any:
        return _run(self._entity.read(entity_type=type, id=id))

    def list(self, *, type: str, limit: int = 50, cursor: str | None = None) -> Any:
        return _run(self._entity.list_(entity_type=type, limit=limit, cursor=cursor))

    def create(self, **kwargs: Any) -> Any:
        return _run(self._entity.create(**_to_python_kwargs(kwargs)))

    def update(self, **kwargs: Any) -> Any:
        return _run(self._entity.update(**_to_python_kwargs(kwargs)))

    def delete(self, **kwargs: Any) -> Any:
        return _run(self._entity.delete(**_to_python_kwargs(kwargs)))

    def move(self, **kwargs: Any) -> Any:
        return _run(self._entity.move(**_to_python_kwargs(kwargs)))

    def write_distilled(self, **kwargs: Any) -> Any:
        return _run(self._entity.write_distilled(**_to_python_kwargs(kwargs)))

    def write_context_overlay(self, **kwargs: Any) -> Any:
        return _run(self._meta.write_context_overlay(**_to_python_kwargs(kwargs)))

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

    def backlinks(self, *, type: str, id: str, origin: str | None = None) -> Any:
        return self._spoke.invoke("graph_backlinks", entity_type=type, id=id, origin=origin)

    def broken_refs(self) -> Any:
        return self._spoke.invoke("graph_broken_refs")

    def walk(self, *, type: str, id: str, steps: int = 1) -> Any:
        return self._spoke.invoke("graph_walk", entity_type=type, id=id, steps=steps)


class LoopbackCtx:
    """What a loopback job sees: the same surface as :class:`JobContext`, but each
    read/write invokes the matching canonical verb over a2kit's internal spoke,
    so writes funnel back through the one single-writer core (no second DB open).

    The spoke posts to a2kit's ``api`` (HTTP) surface, which binds each wire param
    by its **Python** name — the ``Field(alias="type")`` OKF alias is honored only
    on the agent-facing MCP surface, not on this internal transport. So the OKF
    job-authoring keyword ``type`` is remapped to ``entity_type`` before the spoke
    call, exactly as :class:`JobContext` does for the direct Python routers.

    ``invoke`` is synchronous (httpx.Client), which matches v0.1 sync jobs — no
    ``asyncio.run`` wrapping (unlike JobContext, which drives the async routers).
    ``ctx.llm`` stays local to the subprocess: heavy compute does not loop back.
    """

    def __init__(self, *, spoke: SpokeClient, llm: LLMAdapter | None = None) -> None:
        self._spoke = spoke
        self.graph = LoopbackGraphFacade(spoke)
        self._llm = llm

    def _call(self, name: str, **kwargs: Any) -> Any:
        return _rehydrate(name, self._spoke.invoke(name, **_to_python_kwargs(kwargs)))

    # --- entity surface (same signatures as JobContext) ---------------------

    def read(self, *, type: str, id: str) -> Any:
        return self._call("entity_read", entity_type=type, id=id)

    def list(self, *, type: str, limit: int = 50, cursor: str | None = None) -> Any:
        return self._call("entity_list_", entity_type=type, limit=limit, cursor=cursor)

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
