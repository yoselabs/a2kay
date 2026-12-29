from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from typing import TYPE_CHECKING, Protocol

from any_llm import ProviderName

from a2kay.core.typed_errors import A2KayError, JobFailedError, NoProviderError, NotFoundError, VersionConflictError
from a2kay.core.writes.write_plan import without_nulls

if TYPE_CHECKING:
    from collections.abc import Generator

    from a2kay.wire.models import CreateResult, DeleteResult, EntityRead, FindPage, WriteResult

PREFIX = "job-failure:"

_raised: ContextVar[set[str] | None] = ContextVar("failure_asks_raised", default=None)


@contextmanager
def failure_run() -> Generator[None]:
    token = _raised.set(set())
    try:
        yield
    finally:
        _raised.reset(token)


class _Graph(Protocol):
    def query(self, **kwargs: object) -> FindPage: ...


class AskContext(Protocol):
    @property
    def graph(self) -> _Graph: ...
    def read(self, *, ref: str, section: str | None = None) -> EntityRead: ...
    def create(self, **kwargs: object) -> CreateResult: ...
    def update(self, **kwargs: object) -> WriteResult: ...
    def delete(self, **kwargs: object) -> DeleteResult: ...


def failure_asks(ctx: AskContext, job: str) -> list[EntityRead]:
    rows: list[EntityRead] = []
    cursor: str | None = None
    while True:
        page = ctx.graph.query(type_="ask", where={"asked_by": PREFIX + job}, limit=200, cursor=cursor)
        rows.extend(ctx.read(ref=r.ref) for r in page.items)
        cursor = page.next_cursor
        if not cursor:
            return rows


def ensure_failure_ask(ctx: AskContext, job: str, exc: Exception, *, ref: str | None = None) -> str:
    message = str(exc) or type(exc).__name__
    error = exc if isinstance(exc, A2KayError) else JobFailedError(message, details={"job": job})
    payload = without_nulls({"job": job, **error.to_envelope_dict(), "message": message})
    if isinstance(error, NoProviderError):
        payload["supported_providers"] = [str(p) for p in ProviderName]
    title = f"Job {job} failed: {message}"[:300]
    if error.hint:
        title += f"; {error.hint}"[:300]
    fields: dict[str, object] = {"asked_by": PREFIX + job, "options": ["acknowledged"], "payload": payload}
    if ref:
        fields["about"] = [ref]
    body = (
        f"{error.hint or 'Inspect the job configuration and its recorded error.'}\n\nDiagnostics: `a2kay admin job_status --name {job}`.\n"
    )
    for held in failure_asks(ctx, job):
        held_payload = held.fields.get("payload")
        if not isinstance(held_payload, dict) or held_payload.get("code") != error.code:
            continue
        if not _same(held, title=title, body=body, payload=payload, ref=ref):
            patch = deepcopy(payload)
            pending: list[tuple[dict[str, object], dict[str, object]]] = [(held_payload, patch)]
            while pending:
                stored, sent = pending.pop()
                pending.extend(
                    (value, target)
                    for key, value in stored.items()
                    if isinstance(value, dict) and isinstance(target := sent.get(key), dict)
                )
                sent.update(dict.fromkeys(stored.keys() - sent.keys()))
            ctx.update(
                ref=held.ref,
                version=held.meta.version,
                title=title,
                body=body,
                fields={**fields, "payload": patch, "answer": None},
                replace=["about"] if ref else None,
            )
        return _raise(held.ref)
    return _raise(ctx.create(type_="ask", title=title, fields=fields, body=body).ref)


def _same(held: EntityRead, *, title: str, body: str, payload: dict[str, object], ref: str | None) -> bool:
    listed = held.fields.get("about")
    entries: list[object] = list(listed) if isinstance(listed, list) else []
    about = [a["ref"] if isinstance(a, dict) else a for a in entries]
    return (
        held.title == title
        and held.body.strip() == body.strip()
        and held.fields.get("payload") == payload
        and not held.fields.get("answer")
        and (ref is None or about == [ref])
    )


def _raise(ref: str) -> str:
    raised = _raised.get()
    if raised is not None:
        raised.add(ref)
    return ref


def resolve_failure_asks(ctx: AskContext, prior: list[EntityRead]) -> None:
    raised = _raised.get() or set()
    for held in prior:
        if held.ref in raised:
            continue
        payload = held.fields.get("payload")
        code = payload.get("code") if isinstance(payload, dict) else None
        if isinstance(code, str) and code in {
            "restricted",
            "private_withheld",
            "consent_declined",
            "consent_unavailable",
            "consent_limit",
        }:
            continue
        try:
            ctx.delete(ref=held.ref, version=held.meta.version)
        except (NotFoundError, VersionConflictError):
            continue
