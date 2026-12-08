"""The bundled project_attachment job's run(ctx, args) logic (ADR 0054).

The use-case scenarios (`read_an_attachment_as_markdown.feature`) drive the reactive run, the
backstop sweep, the unverified bytes and the second run over a real vault. What is left here is
what they do not reach: an entity holding several attachments, only the pending ones converted;
and a file a converter is chosen for but cannot read, recorded ``failed`` with the converter's
reason. Driven against a fake ctx whose ``attachment`` serves bytes stored under ``tmp_path``.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, override

from a2kay.bootstrap.jobs import project_attachment
from a2kay.wire.models import AttachmentInfo, AttachmentResult, EntityMeta, EntityRead, ProjectionInfo, WriteResult
from tests._helpers import FakeCtxBase, as_str, maps

if TYPE_CHECKING:
    from pathlib import Path

_REF = "doc/deck"
_URI = f"kay://entity/{_REF}"


class _FakeCtx(FakeCtxBase):
    """Reads one doc; ``attachment`` serves the bytes under ``folder``; records every projection written."""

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

    result = project_attachment.run(ctx, {"node_uris": [_URI]})

    assert maps(result["results"])[0]["status"] == "failed"
    (written,) = ctx.written
    assert written["status"] == "failed"
    assert written["text"] is None
    assert "scan.pdf" in as_str(written["reason"])
