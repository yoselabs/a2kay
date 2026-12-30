from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, override
from unittest.mock import Mock

import pytest

from a2kay.bundled_jobs import project_attachment
from a2kay.core.typed_errors import NotFoundError, PrivateWithheldError, RestrictedError
from a2kay.jobsdk.ctx import GraphFacadeLike, LoopbackCtx
from a2kay.services.jobs.failure_asks import failure_run
from a2kay.services.jobs.spoke_client import rehydrate
from a2kay.wire.models import AttachmentInfo, AttachmentResult, CreateResult, EntityMeta, EntityRead, FindPage, ProjectionInfo, WriteResult
from tests._helpers import FakeCtxBase, as_str, maps

if TYPE_CHECKING:
    from pathlib import Path

_REF = "doc/deck"
_URI = f"kay://entity/{_REF}"


class _FakeCtx(FakeCtxBase):
    def __init__(self, folder: Path, attachments: list[AttachmentInfo]) -> None:
        self._folder = folder
        self._read = EntityRead(ref=_REF, type="doc", id="deck", title="Deck", meta=EntityMeta(version="v1", attachments=attachments))
        self.written: list[dict[str, object]] = []

    @override
    def read(self, *, ref: str, section: str | None = None) -> EntityRead:
        return self._read

    @override
    def attachment(self, *, ref: str, name: str | None = None) -> AttachmentResult:
        assert name is not None
        data = (self._folder / name).read_bytes()
        return AttachmentResult(ref=ref, name=name, size=len(data), bytes=data)

    @override
    def write_projection(self, **kwargs: object) -> WriteResult:
        self.written.append(kwargs)
        return WriteResult(ref=as_str(kwargs["ref"]), version="v2", changed=True)


def _stored(folder: Path, name: str, data: bytes, media_type: str, status: str | None) -> AttachmentInfo:
    (folder / name).write_bytes(data)
    projection = ProjectionInfo(status=status) if status is not None else None
    sha = hashlib.sha256(data).hexdigest()
    return AttachmentInfo(name=name, media_type=media_type, size=len(data), role="supporting", sha256=sha, projection=projection)


def test_only_the_pending_attachments_of_an_entity_are_converted(tmp_path: Path) -> None:
    deck = _stored(tmp_path, "deck.html", b"<html><body><p>Berth four opens in May.</p></body></html>", "text/html", "pending")
    notes = _stored(tmp_path, "notes.md", b"Berth notes.\n", "text/markdown", None)
    done = _stored(tmp_path, "memo.html", b"<html><body><p>Done already.</p></body></html>", "text/html", "done")
    ctx = _FakeCtx(tmp_path, [deck, notes, done])

    result = project_attachment.run(ctx, {"node_uris": [_URI]})

    assert [r["name"] for r in maps(result["results"])] == ["deck.html"]
    (written,) = ctx.written
    assert (written["name"], written["status"], written["sha256"]) == ("deck.html", "done", deck.sha256)
    assert "Berth four opens in May." in as_str(written["text"])


def test_a_file_the_converter_cannot_read_is_recorded_failed_with_its_reason(tmp_path: Path) -> None:
    broken = _stored(tmp_path, "scan.pdf", b"not a pdf at all", "application/pdf", "pending")
    ctx = _FakeCtx(tmp_path, [broken])
    diagnostics: list[dict[str, object]] = []

    def retain(_job: str, diagnostic: dict[str, object]) -> None:
        diagnostics.append(diagnostic)

    with failure_run(retain=retain):
        result = project_attachment.run(ctx, {"node_uris": [_URI]})

    assert maps(result["results"])[0]["status"] == "failed"
    (written,) = ctx.written
    assert written["status"] == "failed"
    assert written["text"] is None
    assert written["reason"] == "conversion_failed"
    assert "scan.pdf" in str(diagnostics)


@pytest.mark.parametrize("reason", ["Zephyr confidential project/zephyr", "attachment_unverified", "conversion_failed"])
def test_legacy_projection_errors_disclose_only_a_safe_code(reason: str) -> None:
    projection = ProjectionInfo(status="failed", reason=reason)
    assert projection.reason == (reason if reason == "attachment_unverified" else "conversion_failed")


@pytest.mark.parametrize("error", [NotFoundError("gone"), RestrictedError("owner only"), PrivateWithheldError("private")])
@pytest.mark.parametrize("spoke", [False, True])
@pytest.mark.parametrize("reactive", [False, True])
def test_unavailable_entities_leave_the_rest_of_the_batch_running(tmp_path: Path, error: Exception, spoke: bool, reactive: bool) -> None:
    deck = _stored(tmp_path, "deck.html", b"<p>Berth four opens.</p>", "text/html", "pending")
    asks: list[dict[str, object]] = []

    class Batch(_FakeCtx):
        @override
        def read(self, *, ref: str, section: str | None = None) -> EntityRead:
            if ref == "ask/removed":
                raise error
            return super().read(ref=ref, section=section)

        @override
        def create(self, **kwargs: object) -> CreateResult:
            asks.append(kwargs)
            return CreateResult(ref="ask/1", version="v1")

    direct = Batch(tmp_path, [deck])
    direct.graph = Mock(
        spec=GraphFacadeLike,
        query=Mock(return_value=FindPage(items=[])),
        pending=Mock(return_value=[{"uri": "kay://entity/ask/removed"}, {"uri": _URI}]),
    )

    class Spoke:
        def invoke(self, name: str, /, **kwargs: object) -> object:
            target = direct.graph if name.startswith("graph_") else direct
            kwargs.pop("bound", None)
            try:
                result = getattr(target, name.split("_", 1)[1])(**kwargs)
            except (NotFoundError, RestrictedError, PrivateWithheldError) as exc:
                raise rehydrate(exc.to_envelope_dict()) from exc
            return result.model_dump(mode="json") if hasattr(result, "model_dump") else result

    ctx = LoopbackCtx(spoke=Spoke()) if spoke else direct
    out = project_attachment.run(ctx, {"node_uris": ["kay://entity/ask/removed", _URI]} if reactive else {})
    assert maps(out["results"])[0]["status"] == "done"
    assert len(direct.written) == 1
    assert len(asks) == (0 if isinstance(error, NotFoundError) else 1)
    if asks:
        fields = asks[0]["fields"]
        assert isinstance(fields, dict)
        assert "about" not in fields
        assert fields["asked_by"] == "job-failure:project-attachment"
