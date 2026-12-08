"""Durable questions for failed jobs, using the existing ask kind and notices.

A failure that repeats unchanged leaves its question untouched: a rewrite is a change event,
and other jobs trigger on change events (a2kay-ypd8). What keeps a run from resolving a
failure that recurred during it is the run's own record of what it raised, not a new version.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Protocol

from any_llm import ProviderName

from a2kay.core.typed_errors import A2KayError, JobFailedError, NoProviderError, NotFoundError, VersionConflictError

if TYPE_CHECKING:
    from collections.abc import Generator

    from a2kay.wire.models import CreateResult, DeleteResult, EntityRead, FindPage, WriteResult

PREFIX = "job-failure:"

# The refs of the questions raised in the current run; None outside a run.
_raised: ContextVar[set[str] | None] = ContextVar("failure_asks_raised", default=None)


@contextmanager
def failure_run() -> Generator[None]:
    """One job run: questions raised inside it are never resolved by it."""
    token = _raised.set(set())
    try:
        yield
    finally:
        _raised.reset(token)


class _Graph(Protocol):
    def query(self, **kwargs: object) -> FindPage: ...


class AskContext(Protocol):
    """Only the job surface used to record and resolve its own failures."""

    @property
    def graph(self) -> _Graph: ...
    def read(self, *, ref: str, section: str | None = None) -> EntityRead: ...
    def create(self, **kwargs: object) -> CreateResult: ...
    def update(self, **kwargs: object) -> WriteResult: ...
    def delete(self, **kwargs: object) -> DeleteResult: ...


def failure_asks(ctx: AskContext, job: str) -> list[EntityRead]:
    """Snapshot existing questions, including answered ones, before a run."""
    rows: list[EntityRead] = []
    cursor: str | None = None
    while True:
        page = ctx.graph.query(type_="ask", where={"asked_by": PREFIX + job}, limit=200, cursor=cursor)
        rows.extend(ctx.read(ref=r.ref) for r in page.items)
        cursor = page.next_cursor
        if not cursor:
            return rows


def ensure_failure_ask(ctx: AskContext, job: str, exc: Exception, *, ref: str | None = None) -> str:
    """Reuse one question per job and error code; a repeat that changes nothing writes nothing."""
    error = exc if isinstance(exc, A2KayError) else JobFailedError(str(exc), details={"job": job})
    payload: dict[str, object] = {"job": job, **error.to_envelope_dict()}
    if isinstance(error, NoProviderError):
        payload["supported_providers"] = [str(p) for p in ProviderName]
    title = f"Job {job} failed: {error}"[:300]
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
            ctx.update(
                ref=held.ref,
                version=held.meta.version,
                title=title,
                body=body,
                fields={**fields, "answer": None},
                replace=["about"] if ref else None,
            )
        return _raise(held.ref)
    return _raise(ctx.create(type_="ask", title=title, fields=fields, body=body).ref)


def _same(held: EntityRead, *, title: str, body: str, payload: dict[str, object], ref: str | None) -> bool:
    """Whether the held question already says this, unanswered and about the same entity."""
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
    """Resolve only questions from before a successful run, leaving any the run raised again."""
    raised = _raised.get() or set()
    for held in prior:
        if held.ref in raised:
            continue
        try:
            ctx.delete(ref=held.ref, version=held.meta.version)
        except (NotFoundError, VersionConflictError):
            continue
