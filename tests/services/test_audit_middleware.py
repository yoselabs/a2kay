from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import NotFoundError, ValidationFailedError
from a2kay.services import audit_middleware
from a2kay.services.audit_middleware import AuditEmitter, audited
from a2kay.services.audit_store import AuditStore

if TYPE_CHECKING:
    from pathlib import Path


class _Stub:
    def __init__(self, audit: AuditEmitter) -> None:
        self.audit = audit

    @audited("entity.read")
    def read(self, *, type_: str, id_: str) -> dict[str, Any]:
        return {"type_": type_, "id": id_, "body": "secret body that must not leak"}

    @audited("entity.update")
    def update(self, *, type_: str, id_: str, body: str, frontmatter: dict[str, Any]) -> str:
        return "ok"

    @audited("entity.create", redact=("attachment_name",))
    def attach(self, *, type_: str, id_: str, file: bytes, attachment_name: str) -> str:
        del file, attachment_name, type_, id_
        return "attached"

    @audited("entity.read")
    def read_missing(self, *, type_: str, id_: str) -> dict[str, Any]:
        del type_
        msg = f"missing {id_}"
        raise NotFoundError(msg)

    @audited("entity.read")
    async def read_cancelled(self) -> dict[str, Any]:
        raise asyncio.CancelledError

    @audited("admin.reindex")
    def interrupted(self) -> None:
        raise KeyboardInterrupt


def _emitter(tmp_path: Path) -> tuple[AuditEmitter, AuditStore]:
    store = AuditStore.open(tmp_path / "audit.jsonl")
    return AuditEmitter(store=store, instance="kay-test"), store


def test_a_cancelled_verb_is_not_logged_as_a_bug(tmp_path: Path) -> None:
    """`asyncio.CancelledError` derives from BaseException, not Exception (a2kay-z4c).

    `_result_label` fell through to `getattr(type(raised), "kind", ...)`, found none, and
    lowercased the class name — so every verb cancelled at serve shutdown left an audit
    row reading `error:bug:CancelledError`. A cancellation is an outcome, not a defect,
    and an audit log that calls it one teaches its reader to ignore `error:bug:`.
    """
    em, store = _emitter(tmp_path)
    stub = _Stub(em)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(stub.read_cancelled())
    rows = store.query()
    assert len(rows) == 1, "a cancelled verb is still recorded"
    assert rows[0].result == "cancelled:CancelledError"


@pytest.mark.parametrize(
    ("method", "kwargs", "dropped"),
    [
        pytest.param(
            "update",
            {"type_": "project", "id_": "P136", "body": "<5000 chars>", "frontmatter": {"tags": ["x"]}},
            ("body", "frontmatter"),
            id="body-and-frontmatter-by-default",
        ),
        # ``file`` is in default redact; ``attachment_name`` is added via decorator redact tuple.
        pytest.param(
            "attach",
            {"type_": "project", "id_": "P136", "file": b"binary blob", "attachment_name": "estimate.xlsx"},
            ("file", "attachment_name"),
            id="attach-binary-and-extra-keys",
        ),
    ],
)
def test_redacted_keys_never_reach_the_audit_row(tmp_path: Path, method: str, kwargs: dict[str, Any], dropped: tuple[str, ...]) -> None:
    em, store = _emitter(tmp_path)
    stub = _Stub(em)
    getattr(stub, method)(**kwargs)
    rows = store.query()
    for key in dropped:
        assert key not in rows[0].args_redacted
    assert rows[0].args_redacted == {"type_": "project", "id_": "P136"}


def test_async_verb_records_one_entry(tmp_path: Path) -> None:
    em, store = _emitter(tmp_path)

    class _AsyncStub:
        def __init__(self, audit: AuditEmitter) -> None:
            self.audit = audit

        @audited("entity.read")
        async def read(self, *, type_: str, id_: str) -> dict[str, Any]:
            await asyncio.sleep(0)
            return {"type_": type_, "id": id_}

    stub = _AsyncStub(em)
    asyncio.run(stub.read(type_="project", id_="P136"))
    assert len(store.query()) == 1
    assert store.query()[0].verb == "entity.read"


def test_validation_warn_result_surfaces_in_label(tmp_path: Path) -> None:
    """Returning an object with ``severity='warn'`` produces ``warn:<type>``."""
    em, store = _emitter(tmp_path)

    class _WarnStub:
        def __init__(self, audit: AuditEmitter) -> None:
            self.audit = audit

        @audited("entity.create")
        def create(self, *, type_: str) -> Any:
            class _Result:
                severity = "warn"

            del type_
            return _Result()

    _WarnStub(em).create(type_="project")
    rows = store.query()
    assert rows[0].result.startswith("warn:")


def test_validation_error_kind_propagates(tmp_path: Path) -> None:
    """A2KayError → result starts with ``error:input:`` (a2effect kind=input)."""
    em, store = _emitter(tmp_path)

    class _BlockStub:
        def __init__(self, audit: AuditEmitter) -> None:
            self.audit = audit

        @audited("entity.create")
        def create(self, *, type_: str) -> Any:
            del type_
            msg = "block"
            raise ValidationFailedError(msg)

    with pytest.raises(ValidationFailedError):
        _BlockStub(em).create(type_="project")
    rows = store.query()
    assert rows[0].result.startswith("error:input:")


def test_decorator_is_noop_when_self_has_no_emitter(tmp_path: Path) -> None:
    """A router without DI-wired audit (e.g., in a fixture) should still work, just silently."""

    class _NoAudit:
        @audited("x.y")
        def go(self, *, n: int) -> int:
            return n * 2

    assert _NoAudit().go(n=3) == 6  # no exception, no recorded entry


class _Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_a_verb_still_running_after_five_seconds_leaves_a_started_line_naming_its_caller_and_args(tmp_path: Path) -> None:
    # a2kay-9shh: a verb is audited when it ends, so the export that froze the server (a2kay-v115) left no trace of its caller.
    clock = _Clock()
    store = AuditStore.open(tmp_path / "audit.jsonl")
    em = AuditEmitter(store=store, instance="kay-test", clock=clock)

    class _Slow:
        audit = em

        @audited("admin.export_vault")
        def export_vault(self, *, target: str, body: str) -> str:
            clock.now = 6.0  # the call is still running when the watch looks
            assert em.announce_slow() == 1
            assert em.announce_slow() == 0  # one line per call, however often the watch looks
            clock.now = 9.0
            return "ok"

    _Slow().export_vault(target=str(tmp_path / "out"), body="never audited")
    rows = store.query(verb="admin.export_vault")
    store.close()
    started, final = (next(r for r in rows if r.result == w) for w in ("started", "ok"))
    assert started.args_redacted == {"target": str(tmp_path / "out")}
    assert started.principal == final.principal == "cli"
    assert started.trace_id == final.trace_id  # the pair reads as one call
    assert started.latency_ms == 6000  # how long it had run when the watch looked


def test_a_verb_that_ends_within_five_seconds_leaves_one_line(tmp_path: Path) -> None:
    clock = _Clock()
    store = AuditStore.open(tmp_path / "audit.jsonl")
    em = AuditEmitter(store=store, instance="kay-test", clock=clock)

    class _Quick:
        audit = em

        @audited("entity.read")
        def read(self, *, id_: str) -> str:
            clock.now = 4.9
            assert em.announce_slow() == 0
            return id_

    _Quick().read(id_="p1")
    assert [r.result for r in store.query()] == ["ok"]
    assert em.announce_slow() == 0  # nothing in flight once it ended
    store.close()


class _McpSession:
    """What `resolve_call` reads off a live FastMCP context: a session id and no client info yet."""

    session_id = "s1"

    class session:  # noqa: N801 — mirrors the attribute path `ctx.session.client_params`
        client_params = None


@pytest.mark.parametrize(
    ("headers", "env", "base"),
    [
        ({"host": "localhost:7842"}, None, "http://localhost:7842"),
        ({"host": "kay.example.com", "x-forwarded-proto": "https", "x-forwarded-prefix": "/kay"}, None, "https://kay.example.com/kay"),
        ({"host": "localhost:7842"}, "https://pinned.example.com/", "https://pinned.example.com"),
        ({}, None, None),  # an MCP session with no HTTP request: stdio
        ({}, "https://pinned.example.com", None),  # nothing serves the web UI on stdio, so the override has nothing to point at
    ],
)
def test_a_call_carries_the_web_base_its_request_reached_the_server_by(
    monkeypatch: pytest.MonkeyPatch, headers: dict[str, str], env: str | None, base: str | None
) -> None:
    monkeypatch.setattr(audit_middleware, "_session", _McpSession)
    monkeypatch.setattr(audit_middleware, "_request_headers", lambda: headers)
    monkeypatch.delenv("A2KAY_WEB_URL", raising=False)
    if env is not None:
        monkeypatch.setenv("A2KAY_WEB_URL", env)
    assert audit_middleware.resolve_call(None, "intro").web_base == base
