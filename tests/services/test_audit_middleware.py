from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import NotFoundError, ValidationFailedError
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


def test_single_entry_per_successful_call(tmp_path: Path) -> None:
    em, store = _emitter(tmp_path)
    stub = _Stub(em)
    stub.read(type_="project", id_="P136")
    rows = store.query()
    assert len(rows) == 1
    assert rows[0].verb == "entity.read"
    assert rows[0].result == "ok"
    assert rows[0].args_redacted == {"type_": "project", "id_": "P136"}
    assert rows[0].latency_ms >= 0


def test_failed_call_still_logs_with_error_label(tmp_path: Path) -> None:
    em, store = _emitter(tmp_path)
    stub = _Stub(em)
    with pytest.raises(NotFoundError):
        stub.read_missing(type_="project", id_="nope")
    rows = store.query()
    assert len(rows) == 1
    assert rows[0].verb == "entity.read"
    assert rows[0].result.startswith("error:input:")  # NotFoundError.kind == 'input'
    assert "NotFoundError" in rows[0].result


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


def test_a_keyboard_interrupt_is_recorded_the_same_way(tmp_path: Path) -> None:
    em, store = _emitter(tmp_path)
    stub = _Stub(em)
    with pytest.raises(KeyboardInterrupt):
        stub.interrupted()
    assert store.query()[0].result == "cancelled:KeyboardInterrupt"


def test_body_and_frontmatter_redacted_by_default(tmp_path: Path) -> None:
    em, store = _emitter(tmp_path)
    stub = _Stub(em)
    stub.update(type_="project", id_="P136", body="<5000 chars>", frontmatter={"tags": ["x"]})
    rows = store.query()
    assert "body" not in rows[0].args_redacted
    assert "frontmatter" not in rows[0].args_redacted
    assert rows[0].args_redacted == {"type_": "project", "id_": "P136"}


def test_attach_redacts_binary_and_extra_keys(tmp_path: Path) -> None:
    em, store = _emitter(tmp_path)
    stub = _Stub(em)
    stub.attach(type_="project", id_="P136", file=b"binary blob", attachment_name="estimate.xlsx")
    rows = store.query()
    # ``file`` is in default redact; ``attachment_name`` is added via decorator redact tuple.
    assert "file" not in rows[0].args_redacted
    assert "attachment_name" not in rows[0].args_redacted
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
