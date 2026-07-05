from __future__ import annotations

import asyncio
from typing import Any

import pytest

from a2kay.core.audit_middleware import AuditEmitter, audited
from a2kay.core.typed_errors import NotFoundError, ValidationError
from a2kay.services.audit_store import AuditStore


class _Stub:
    def __init__(self, audit: AuditEmitter) -> None:
        self.audit = audit

    @audited("entity.read")
    def read(self, *, entity_type: str, id: str) -> dict[str, Any]:
        return {"entity_type": entity_type, "id": id, "body": "secret body that must not leak"}

    @audited("entity.update")
    def update(self, *, entity_type: str, id: str, body: str, frontmatter: dict[str, Any]) -> str:
        return "ok"

    @audited("entity.upload", redact=("filename",))
    def upload(self, *, parent_type: str, parent_id: str, file: bytes, filename: str) -> str:
        del file, filename, parent_type, parent_id
        return "uploaded"

    @audited("entity.read")
    def read_missing(self, *, entity_type: str, id: str) -> dict[str, Any]:
        del entity_type
        raise NotFoundError(f"missing {id}")


def _emitter() -> tuple[AuditEmitter, AuditStore]:
    store = AuditStore.open(":memory:")
    return AuditEmitter(store=store, instance="kay-test"), store


def test_single_entry_per_successful_call() -> None:
    em, store = _emitter()
    stub = _Stub(em)
    stub.read(entity_type="project", id="P136")
    rows = store.query()
    assert len(rows) == 1
    assert rows[0].verb == "entity.read"
    assert rows[0].result == "ok"
    assert rows[0].args_redacted == {"entity_type": "project", "id": "P136"}
    assert rows[0].latency_ms >= 0


def test_failed_call_still_logs_with_error_label() -> None:
    em, store = _emitter()
    stub = _Stub(em)
    with pytest.raises(NotFoundError):
        stub.read_missing(entity_type="project", id="nope")
    rows = store.query()
    assert len(rows) == 1
    assert rows[0].verb == "entity.read"
    assert rows[0].result.startswith("error:input:")  # NotFoundError.kind == 'input'
    assert "NotFoundError" in rows[0].result


def test_body_and_frontmatter_redacted_by_default() -> None:
    em, store = _emitter()
    stub = _Stub(em)
    stub.update(entity_type="project", id="P136", body="<5000 chars>", frontmatter={"tags": ["x"]})
    rows = store.query()
    assert "body" not in rows[0].args_redacted
    assert "frontmatter" not in rows[0].args_redacted
    assert rows[0].args_redacted == {"entity_type": "project", "id": "P136"}


def test_upload_redacts_binary_and_extra_keys() -> None:
    em, store = _emitter()
    stub = _Stub(em)
    stub.upload(parent_type="project", parent_id="P136", file=b"binary blob", filename="estimate.xlsx")
    rows = store.query()
    # ``file`` is in default redact; ``filename`` is added via decorator redact tuple.
    assert "file" not in rows[0].args_redacted
    assert "filename" not in rows[0].args_redacted
    assert rows[0].args_redacted == {"parent_type": "project", "parent_id": "P136"}


def test_async_verb_records_one_entry() -> None:
    em, store = _emitter()

    class _AsyncStub:
        def __init__(self, audit: AuditEmitter) -> None:
            self.audit = audit

        @audited("entity.read")
        async def read(self, *, entity_type: str, id: str) -> dict[str, Any]:
            await asyncio.sleep(0)
            return {"entity_type": entity_type, "id": id}

    stub = _AsyncStub(em)
    asyncio.run(stub.read(entity_type="project", id="P136"))
    assert store.count() == 1
    assert store.query()[0].verb == "entity.read"


def test_validation_warn_result_surfaces_in_label() -> None:
    """Returning an object with ``severity='warn'`` produces ``warn:<type>``."""
    em, store = _emitter()

    class _WarnStub:
        def __init__(self, audit: AuditEmitter) -> None:
            self.audit = audit

        @audited("entity.create")
        def create(self, *, entity_type: str) -> Any:
            class _Result:
                severity = "warn"

            del entity_type
            return _Result()

    _WarnStub(em).create(entity_type="project")
    rows = store.query()
    assert rows[0].result.startswith("warn:")


def test_validation_error_kind_propagates() -> None:
    """ValidationError → result starts with ``error:input:`` (a2effect kind=input)."""
    em, store = _emitter()

    class _BlockStub:
        def __init__(self, audit: AuditEmitter) -> None:
            self.audit = audit

        @audited("entity.create")
        def create(self, *, entity_type: str) -> Any:
            del entity_type
            raise ValidationError("block")

    with pytest.raises(ValidationError):
        _BlockStub(em).create(entity_type="project")
    rows = store.query()
    assert rows[0].result.startswith("error:input:")


def test_decorator_is_noop_when_self_has_no_emitter() -> None:
    """A router without DI-wired audit (e.g., in a fixture) should still work, just silently."""

    class _NoAudit:
        @audited("x.y")
        def go(self, *, n: int) -> int:
            return n * 2

    assert _NoAudit().go(n=3) == 6  # no exception, no recorded entry
