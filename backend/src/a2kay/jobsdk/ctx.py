from __future__ import annotations

import asyncio
import json
import uuid
from typing import TYPE_CHECKING, Protocol, cast, overload

from page_tsv import Page

from a2kay.core.calls.call_context import Call, as_job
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
    UiModel,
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
    from a2kay.services.llm import JobLLM

type _Refs = list[str | dict[str, object]]


def _run[T](awaitable: Awaitable[T], job: Call) -> T:
    with as_job(job):
        return asyncio.run(cast("Coroutine[object, object, T]", awaitable))


def _forward(verb: Callable[..., Awaitable[object]], kwargs: Mapping[str, object], job: Call) -> object:
    return _run(verb(**kwargs), job)


class _LazyConfig:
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
    def __init__(self, graph_router: GraphRouter, job: str | Call = "direct") -> None:
        self._g = graph_router
        self._job = Call(principal=f"job:{job}", job_run=uuid.uuid4().hex[:12]) if isinstance(job, str) else job

    def query(self, **kwargs: object) -> FindPage:
        return cast("FindPage", _forward(self._g.query, kwargs, self._job))

    def backlinks(self, *, type_: str, id_: str, origin: str | None = None) -> list[dict[str, object]]:
        return _run(self._g.backlinks(type_=type_, id_=id_, origin=origin), self._job)

    def broken_refs(self) -> list[dict[str, object]]:
        return _run(self._g.broken_refs(), self._job)

    def walk(self, *, type_: str, id_: str, steps: int = 1) -> WalkResult:
        return _run(self._g.walk(type_=type_, id_=id_, steps=steps), self._job)

    def pending(self) -> list[dict[str, object]]:
        return _run(self._g.pending(), self._job)

    def edges(self, *, edge_type: str, source_type: str | None = None, limit: int = 500, cursor: str | None = None) -> Page[EdgeRow]:
        return _run(self._g.edges(edge_type=edge_type, source_type=source_type, limit=limit, cursor=cursor), self._job)


class JobContext:
    def has_queue(self, type_: str) -> bool:
        return self._entity.has_queue(type_)

    def __init__(
        self,
        *,
        entity_router: EntityRouter,
        graph_router: GraphRouter,
        meta_router: MetaRouter,
        search_router: SearchRouter | None = None,
        llm: JobLLM | None = None,
        config_factory: Callable[[], BaseModel] | None = None,
        job: str = "direct",
        job_paid: bool | None = None,
    ) -> None:
        self._entity = entity_router
        self._meta = meta_router
        self._search = search_router
        self._job = Call(principal=f"job:{job}", job_run=uuid.uuid4().hex[:12], job_paid=job_paid)
        self.graph = GraphFacade(graph_router, self._job)
        self._llm = llm
        self._config = _LazyConfig(config_factory)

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
        sent = _read_args(ref, refs, section, aspect, outline=outline)
        return cast("EntityRead | ReadBatchResult", _forward(self._entity.read, sent, self._job))

    def list(self, *, type_: str, limit: int = 50, cursor: str | None = None) -> FindPage:
        return self.graph.query(type_=type_, limit=limit, cursor=cursor)

    def create(self, **kwargs: object) -> CreateResult:
        return cast("CreateResult", _forward(self._entity.create, kwargs, self._job))

    def update(self, **kwargs: object) -> WriteResult:
        return cast("WriteResult", _forward(self._entity.update, kwargs, self._job))

    def delete(self, **kwargs: object) -> DeleteResult:
        return cast("DeleteResult", _forward(self._entity.delete, kwargs, self._job))

    def attachment(self, *, ref: str, name: str | None = None) -> AttachmentResult:
        return _run(self._entity.attachment(ref=ref, name=name, bound="store"), self._job)

    def split(self, **kwargs: object) -> SplitResult:
        return cast("SplitResult", _forward(self._entity.split, kwargs, self._job))

    def write_distilled(self, **kwargs: object) -> WriteResult:
        return cast("WriteResult", _forward(self._entity.write_distilled, kwargs, self._job))

    def write_projection(self, **kwargs: object) -> WriteResult:
        return cast("WriteResult", _forward(self._entity.write_projection, kwargs, self._job))

    def search(self, query: str, *, kinds: Sequence[str] | None = None, mode: SearchMode = "hybrid", limit: int = 8) -> SearchPage:
        if self._search is None:
            msg = "this ctx was built without a search router"
            raise RuntimeError(msg)
        return _run(self._search.search(query=query, kinds=list(kinds) if kinds is not None else None, mode=mode, limit=limit), self._job)

    @property
    def llm(self) -> JobLLM:
        if self._llm is None:
            msg = "this job did not declare needs=['llm'] or no provider is configured"
            raise NoProviderError(msg)
        return self._llm

    @property
    def config(self) -> BaseModel:
        return self._config.get()


class SpokeClient(Protocol):
    def invoke(self, name: str, /, **kwargs: object) -> object: ...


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
    sent: dict[str, object] = {"ref": ref, "section": section} if refs is None else {"refs": refs, "section": section}
    if aspect is not None:
        sent["aspect"] = aspect
    if outline:
        sent["outline"] = True
    return sent


def _rehydrate(name: str, result: object) -> object:
    model = _RESPONSE_MODELS.get(name)
    if name in _BATCH_MODELS and isinstance(result, dict) and "results" in result:
        model = _BATCH_MODELS[name]
    if model is not None and isinstance(result, dict):
        return model.model_validate_json(json.dumps(result))
    return result


class LoopbackGraphFacade:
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
        return cast("list[dict[str, object]]", self._spoke.invoke("graph_pending"))

    def edges(self, *, edge_type: str, source_type: str | None = None, limit: int = 500, cursor: str | None = None) -> Page[EdgeRow]:
        result = self._spoke.invoke("graph_edges", edge_type=edge_type, source_type=source_type, limit=limit, cursor=cursor)
        return cast("Page[EdgeRow]", _rehydrate("graph_edges", result))


class LoopbackCtx:
    def has_queue(self, type_: str) -> bool:
        ui = UiModel.model_validate(self._spoke.invoke("ontology_ui"))
        return any(kind.name == type_ and bool(kind.ui and kind.ui.get("queue")) for kind in ui.kinds)

    def __init__(self, *, spoke: SpokeClient, llm: JobLLM | None = None, config_factory: Callable[[], BaseModel] | None = None) -> None:
        self._spoke = spoke
        self.graph = LoopbackGraphFacade(spoke)
        self._llm = llm
        self._config = _LazyConfig(config_factory)

    def _call(self, verb_name: str, /, **kwargs: object) -> object:
        return _rehydrate(verb_name, self._spoke.invoke(verb_name, **kwargs))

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

    @property
    def llm(self) -> JobLLM:
        if self._llm is None:
            msg = "this job did not declare needs=['llm'] or no provider is configured"
            raise NoProviderError(msg)
        return self._llm

    @property
    def config(self) -> BaseModel:
        return self._config.get()


class GraphFacadeLike(Protocol):
    def query(self, **kwargs: object) -> FindPage: ...
    def backlinks(self, *, type_: str, id_: str, origin: str | None = ...) -> list[dict[str, object]]: ...
    def broken_refs(self) -> list[dict[str, object]]: ...
    def walk(self, *, type_: str, id_: str, steps: int = ...) -> object: ...
    def pending(self) -> list[dict[str, object]]: ...
    def edges(self, *, edge_type: str, source_type: str | None = ..., limit: int = ..., cursor: str | None = ...) -> Page[EdgeRow]: ...


class JobCtx(Protocol):
    @property
    def graph(self) -> GraphFacadeLike: ...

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
    def llm(self) -> JobLLM: ...

    @property
    def config(self) -> BaseModel: ...


__all__ = ["GraphFacadeLike", "JobContext", "JobCtx", "LoopbackCtx"]


class QueueJobCtx(JobCtx, Protocol):
    def has_queue(self, type_: str) -> bool: ...
