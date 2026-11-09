"""Durable questions for failed jobs, using the existing ask kind and notices."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

from anyllm import ProviderName

from a2kay.core.typed_errors import A2KayError, JobFailedError, NoProviderError, NotFoundError, VersionConflictError

if TYPE_CHECKING:
    from a2kay.wire.models import CreateResult, DeleteResult, EntityRead, FindPage, WriteResult

PREFIX = "job-failure:"


class _Graph(Protocol):
    def query(self, **kwargs: Any) -> FindPage: ...


class AskContext(Protocol):
    """Only the job surface used to record and resolve its own failures."""

    @property
    def graph(self) -> _Graph: ...
    def read(self, *, ref: str, section: str | None = None) -> EntityRead: ...
    def create(self, **kwargs: Any) -> CreateResult: ...
    def update(self, **kwargs: Any) -> WriteResult: ...
    def delete(self, **kwargs: Any) -> DeleteResult: ...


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
    """Reuse one question per job and error code; repeating a failure does not spam notices."""
    error = exc if isinstance(exc, A2KayError) else JobFailedError(str(exc), details={"job": job})
    payload = {"job": job, "occurrences": 1, **error.to_envelope_dict()}
    if isinstance(error, NoProviderError):
        payload["supported_providers"] = [str(p) for p in ProviderName]
    title = f"Job {job} failed: {error}"[:300]
    if error.hint:
        title += f"; {error.hint}"[:300]
    fields: dict[str, Any] = {"asked_by": PREFIX + job, "options": ["acknowledged"], "payload": payload}
    if ref:
        fields["about"] = [ref]
    body = (
        f"{error.hint or 'Inspect the job configuration and its recorded error.'}\n\nDiagnostics: `a2kay admin job_status --name {job}`.\n"
    )
    for held in failure_asks(ctx, job):
        if (held.fields.get("payload") or {}).get("code") != error.code:
            continue
        count: object = (held.fields.get("payload") or {}).get("occurrences", 0)
        payload["occurrences"] = (count if isinstance(count, int) else 0) + 1
        # A new failure changes the version, so a run cannot resolve a failure that recurred during it.
        ctx.update(
            ref=held.ref,
            version=held.meta.version,
            title=title,
            body=body,
            fields={**fields, "answer": None},
            replace=["about"] if ref else None,
        )
        return held.ref
    return ctx.create(type_="ask", title=title, fields=fields, body=body).ref


def resolve_failure_asks(ctx: AskContext, prior: list[EntityRead]) -> None:
    """Resolve only questions from before a successful run, leaving new or changed failures."""
    for held in prior:
        try:
            ctx.delete(ref=held.ref, version=held.meta.version)
        except (NotFoundError, VersionConflictError):
            continue
