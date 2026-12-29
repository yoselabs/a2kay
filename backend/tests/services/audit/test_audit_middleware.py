from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.calls.call_context import Call, as_job
from a2kay.core.typed_errors import NotFoundError, ValidationFailedError
from a2kay.services.audit.middleware import AuditEmitter, audited, resolve_call
from a2kay.services.audit.store import AuditStore

if TYPE_CHECKING:
    from pathlib import Path


class _Stub:
    def __init__(self, audit: AuditEmitter) -> None:
        self.audit = audit

    @audited("entity.read")
    def read(self, *, type_: str, id_: str) -> dict[str, object]:
        return {"type_": type_, "id": id_, "body": "secret body that must not leak"}

    @audited("entity.update")
    def update(self, *, type_: str, id_: str, body: str, frontmatter: dict[str, object]) -> str:
        return "ok"

    @audited("entity.create", redact=("attachment_name",))
    def attach(self, *, type_: str, id_: str, file: bytes, attachment_name: str) -> str:
        del file, attachment_name, type_, id_
        return "attached"

    @audited("entity.read")
    def read_missing(self, *, type_: str, id_: str) -> dict[str, object]:
        del type_
        msg = f"missing {id_}"
        raise NotFoundError(msg)

    @audited("entity.read")
    async def read_cancelled(self) -> dict[str, object]:
        raise asyncio.CancelledError

    @audited("admin.reindex")
    def interrupted(self) -> None:
        raise KeyboardInterrupt


def _emitter(tmp_path: Path) -> tuple[AuditEmitter, AuditStore]:
    store = AuditStore.open(tmp_path / "audit.jsonl")
    return AuditEmitter(store=store, instance="kay-test"), store


@pytest.mark.parametrize("paid", [None, False, True])
def test_direct_job_calls_keep_model_capability(paid: bool | None) -> None:
    with as_job(Call(principal="job:probe", job_run="run-1", job_paid=paid)):
        call = resolve_call(None, "entity.create")
    assert call.job_paid is paid
    assert call.principal == "job:probe"


def test_a_cancelled_verb_is_not_logged_as_a_bug(tmp_path: Path) -> None:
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
        pytest.param(
            "attach",
            {"type_": "project", "id_": "P136", "file": b"binary blob", "attachment_name": "estimate.xlsx"},
            ("file", "attachment_name"),
            id="attach-binary-and-extra-keys",
        ),
    ],
)
def test_redacted_keys_never_reach_the_audit_row(tmp_path: Path, method: str, kwargs: dict[str, object], dropped: tuple[str, ...]) -> None:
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
        async def read(self, *, type_: str, id_: str) -> dict[str, object]:
            await asyncio.sleep(0)
            return {"type_": type_, "id": id_}

    stub = _AsyncStub(em)
    asyncio.run(stub.read(type_="project", id_="P136"))
    assert len(store.query()) == 1
    assert store.query()[0].verb == "entity.read"


def test_validation_warn_result_surfaces_in_label(tmp_path: Path) -> None:
    em, store = _emitter(tmp_path)

    class _WarnStub:
        def __init__(self, audit: AuditEmitter) -> None:
            self.audit = audit

        @audited("entity.create")
        def create(self, *, type_: str) -> object:
            class _Result:
                severity = "warn"

            del type_
            return _Result()

    _WarnStub(em).create(type_="project")
    rows = store.query()
    assert rows[0].result.startswith("warn:")


def test_validation_error_kind_propagates(tmp_path: Path) -> None:
    em, store = _emitter(tmp_path)

    class _BlockStub:
        def __init__(self, audit: AuditEmitter) -> None:
            self.audit = audit

        @audited("entity.create")
        def create(self, *, type_: str) -> object:
            del type_
            msg = "block"
            raise ValidationFailedError(msg)

    with pytest.raises(ValidationFailedError):
        _BlockStub(em).create(type_="project")
    rows = store.query()
    assert rows[0].result.startswith("error:input:")


def test_decorator_is_noop_when_self_has_no_emitter(tmp_path: Path) -> None:

    class _NoAudit:
        @audited("x.y")
        def go(self, *, n: int) -> int:
            return n * 2

    assert _NoAudit().go(n=3) == 6


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_a_verb_still_running_after_five_seconds_leaves_a_started_line_naming_its_caller_and_args(tmp_path: Path) -> None:
    clock = _Clock()
    store = AuditStore.open(tmp_path / "audit.jsonl")
    em = AuditEmitter(store=store, instance="kay-test", clock=clock)

    class _Slow:
        audit = em

        @audited("admin.export_vault")
        def export_vault(self, *, target: str, body: str) -> str:
            clock.now = 6.0
            assert em.announce_slow() == 1
            assert em.announce_slow() == 0
            clock.now = 9.0
            return "ok"

    _Slow().export_vault(target=str(tmp_path / "out"), body="never audited")
    rows = store.query(verb="admin.export_vault")
    store.close()
    started, final = (next(r for r in rows if r.result == w) for w in ("started", "ok"))
    assert started.args_redacted == {"target": str(tmp_path / "out")}
    assert started.principal == final.principal == "cli"
    assert started.trace_id == final.trace_id
    assert started.latency_ms == 6000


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
    assert em.announce_slow() == 0
    store.close()


class _McpSession:
    session_id = "s1"

    class session:  # noqa: N801
        client_params = None
