from __future__ import annotations

import traceback
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Protocol

from any_llm import ProviderName

from a2kay.core.typed_errors import A2KayError, JobFailedError, NoProviderError, NotFoundError, VersionConflictError, error_for

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from a2kay.wire.models import CreateResult, DeleteResult, EntityRead, FindPage, WriteResult

PREFIX = "job-failure:"

_raised: ContextVar[set[str] | None] = ContextVar("failure_asks_raised", default=None)
_retain: ContextVar[Callable[[str, dict[str, object]], None] | None] = ContextVar("failure_ask_retention", default=None)
OWNER_HINT = "The owner should inspect local job history with `a2kay admin job_status --name <job>`."


@contextmanager
def failure_run(*, retain: Callable[[str, dict[str, object]], None] | None = None) -> Generator[None]:
    token = _raised.set(set())
    retain_token = _retain.set(retain if retain is not None else _retain.get())
    try:
        yield
    finally:
        _retain.reset(retain_token)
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
        for row in page.items:
            held = ctx.read(ref=row.ref)
            stored = held.fields.get("payload")
            code = stored.get("code") if isinstance(stored, dict) else None
            payload = failure_payload(job, code)
            title, body = _wording(job, payload)
            if not _same(held, title=title, body=body, payload=payload):
                record_failure(job, {"legacy_ask": held.model_dump(mode="json")})
                patch = {**payload, **dict.fromkeys(stored.keys() - payload.keys())} if isinstance(stored, dict) else payload
                ctx.update(
                    ref=held.ref,
                    version=held.meta.version,
                    title=title,
                    body=body,
                    fields={"payload": patch, "about": None, "answer": None},
                )
                held = ctx.read(ref=held.ref)
            rows.append(held)
        cursor = page.next_cursor
        if not cursor:
            return rows


def ensure_failure_ask(ctx: AskContext, job: str, exc: Exception, *, ref: str | None = None) -> str:
    record_failure(
        job,
        {
            "job": job,
            "ref": ref,
            "exception": type(exc).__name__,
            "message": str(exc),
            "error": exc.to_envelope_dict() if isinstance(exc, A2KayError) else None,
            "traceback": "".join(traceback.format_exception(exc)),
        },
    )
    payload = failure_payload(job, exc.code if isinstance(exc, A2KayError) else None)
    title, body = _wording(job, payload)
    fields: dict[str, object] = {"asked_by": PREFIX + job, "options": ["acknowledged"], "payload": payload}
    for held in failure_asks(ctx, job):
        held_payload = held.fields.get("payload")
        if not isinstance(held_payload, dict) or held_payload.get("code") != payload["code"]:
            continue
        if held.fields.get("answer"):
            ctx.update(ref=held.ref, version=held.meta.version, fields={"answer": None})
        return _raise(held.ref)
    return _raise(ctx.create(type_="ask", title=title, fields=fields, body=body).ref)


def record_failure(job: str, diagnostic: dict[str, object]) -> None:
    retain = _retain.get()
    if retain is not None:
        retain(job, diagnostic)


def failure_payload(job: str, code: object) -> dict[str, object]:
    error = error_for({"code": code}) if isinstance(code, str) else None
    error = error or JobFailedError("Job failed.")
    hint = OWNER_HINT
    if isinstance(error, NoProviderError):
        hint = "Configure a supported model provider, such as claude-code-cli, on this server. " + OWNER_HINT
    payload: dict[str, object] = {
        "job": job,
        "code": error.code,
        "message": "Job failed.",
        "hint": hint,
        "retryable": error.retryable,
    }
    if isinstance(error, NoProviderError):
        payload["supported_providers"] = [str(p) for p in ProviderName]
    return payload


def _wording(job: str, payload: dict[str, object]) -> tuple[str, str]:
    return f"Job {job} failed: {payload['code']}; {payload['hint']}"[:300], f"{payload['hint']}\n"


def _same(held: EntityRead, *, title: str, body: str, payload: dict[str, object]) -> bool:
    return (
        held.title == title and held.body.strip() == body.strip() and held.fields.get("payload") == payload and not held.fields.get("about")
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
