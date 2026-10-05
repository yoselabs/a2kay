"""Unit test for the bundled project_attachment job's run(ctx, args) logic.

Drives the job against a fake ctx (recorded reads/updates) whose ``attachment``
serves bytes stored under ``tmp_path``. Covers the
reactive path (a pending artifact is projected → managed region + ``done``), the
failed-conversion path (unsupported binary → ``failed`` + entity intact), the
pending-guard (a ``done`` entity is a clean no-op — this is what breaks the
self-trigger loop), and the backstop sweep (enumerates ``ctx.graph.pending()``).

Uses html (trafilatura) / an unsupported extension — never docling — so no ML
model download. Every byte lands under ``tmp_path``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

from a2kay.bootstrap.jobs import project_attachment
from a2kay.jobsdk.ctx import JobContext
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.projection import PROJECTION_END, PROJECTION_START
from a2kay.services.validation import ValidationService
from a2kay.wire.models import Attach, AttachmentInfo, AttachmentResult, EntityMeta, EntityRead, ProjectionInfo, WriteResult
from tests._helpers import FakeCtxBase, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

_REF = "artifact/deck"


def _Read(*, body: str, status: str | None, attachments: list[AttachmentInfo]) -> EntityRead:  # noqa: N802 — reads as the class it replaced
    """The wire model the real `ctx.read` returns, not a shape with three attributes.

    A double that returns its own type is a double the checker cannot compare against
    the thing it stands in for — and `JobCtx` is a Protocol precisely so it can."""
    projection = ProjectionInfo(status=status) if status is not None else None
    meta = EntityMeta(version="v1", attachments=attachments, projection=projection)
    return EntityRead(ref=_REF, type="artifact", id="deck", title="Deck", body=body, meta=meta)


class _GraphFacade:
    def __init__(self, pending: list[dict[str, Any]]) -> None:
        self._pending = pending

    def pending(self) -> list[dict[str, Any]]:
        return self._pending


class _FakeCtx(FakeCtxBase):
    """Records reads/updates; ``read`` reflects the latest update's projection/body.

    ``attachment`` serves the bytes stored under ``attachments_dir`` — the store the
    real ``ctx.attachment`` reads from, never a path the job opens itself.
    """

    def __init__(self, entities: dict[str, EntityRead], attachments_dir: Path, pending: list[dict[str, Any]] | None = None) -> None:
        self._entities = entities
        self._attachments_dir = attachments_dir
        self.graph = _GraphFacade(pending or [])
        self.updated: list[dict[str, Any]] = []

    def seed(self, ref: str, read: EntityRead) -> None:
        self._entities[ref] = read

    @override
    def read(self, *, ref: str, section: str | None = None) -> EntityRead:
        return self._entities[ref]

    @override
    def attachment(self, *, ref: str, name: str | None = None) -> AttachmentResult:
        assert name is not None
        data = (self._attachments_dir / name).read_bytes()
        return AttachmentResult(ref=ref, name=name, size=len(data), bytes=data)

    @override
    def update(self, **kwargs: Any) -> WriteResult:
        self.updated.append(kwargs)
        # Reflect the write back so a re-read sees the new status/body (self-trigger).
        ref = kwargs["ref"]
        entity = self._entities[ref]
        status = (kwargs.get("projection") or {}).get("status")
        body = entity.body if kwargs.get("body") is None else kwargs["body"]
        self._entities[ref] = _Read(body=body, status=status, attachments=entity.meta.attachments)
        return WriteResult(ref=ref, version="v2")


def _vault_with_artifact(tmp_path: Path, attachment_name: str, attachment_bytes: bytes) -> _FakeCtx:
    """An artifact entity pending projection, with its source attachment stored under tmp_path."""
    att_dir = tmp_path / "deck.attachments"
    att_dir.mkdir(parents=True, exist_ok=True)
    (att_dir / attachment_name).write_bytes(attachment_bytes)
    info = AttachmentInfo(name=attachment_name, media_type="text/html", size=len(attachment_bytes), role="source")
    read = _Read(body="human note above\n", status="pending", attachments=[info])
    return _FakeCtx({_REF: read}, att_dir)


def test_reactive_projects_html_and_marks_done(tmp_path: Path) -> None:
    ctx = _vault_with_artifact(tmp_path, "deck.html", b"<html><body><h1>Deck</h1><p>hello world</p></body></html>")

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["mode"] == "reactive"
    assert result["results"][0]["projected"] is True
    assert result["results"][0]["status"] == "done"
    # Exactly one update: pending → done with the managed region filled.
    (update,) = ctx.updated
    assert update["ref"] == _REF
    assert update["projection"]["status"] == "done"
    assert PROJECTION_START in update["body"]
    assert PROJECTION_END in update["body"]
    # Human prose outside the region is preserved.
    assert "human note above" in update["body"]
    assert "hello world" in update["body"].lower()


def test_failed_conversion_marks_failed_and_keeps_entity(tmp_path: Path) -> None:
    ctx = _vault_with_artifact(tmp_path, "mystery.zzz", b"binary noise")

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["results"][0]["status"] == "failed"
    assert ctx.updated[-1]["projection"]["status"] == "failed"
    # The entity is still readable (present) after a failed conversion.
    projection = ctx.read(ref=_REF).meta.projection
    assert projection is not None
    assert projection.status == "failed"


def test_done_entity_is_a_noop_breaking_self_trigger(tmp_path: Path) -> None:
    ctx = _vault_with_artifact(tmp_path, "deck.html", b"<html><body>x</body></html>")
    pending = ctx.read(ref=_REF)
    ctx.seed(_REF, _Read(body=pending.body, status="done", attachments=pending.meta.attachments))  # already projected

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["results"][0]["projected"] is False
    assert result["results"][0]["reason"] == "not_pending"
    assert ctx.updated == [], "a done entity must not be re-written (no self-trigger loop)"


def test_backstop_sweep_projects_all_pending(tmp_path: Path) -> None:
    ctx = _vault_with_artifact(tmp_path, "deck.html", b"<html><body><p>swept</p></body></html>")
    ctx.graph = _GraphFacade([{"uri": "kay://entity/artifact/deck"}])

    # No node_uri in args → backstop sweep enumerates ctx.graph.pending().
    result = project_attachment.run(ctx, {})

    assert result["mode"] == "backstop"
    assert result["results"][0]["status"] == "done"
    assert ctx.updated[-1]["projection"]["status"] == "done"


def test_missing_source_attachment_marks_failed(tmp_path: Path) -> None:
    ctx = _FakeCtx({_REF: _Read(body="", status="pending", attachments=[])}, tmp_path)

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["results"][0]["reason"] == "no_source_attachment"
    assert ctx.updated[-1]["projection"] == {"status": "failed", "reason": "no_source_attachment"}


# --- the source must be the bytes the manifest recorded (attachments-behind-a-blob-store D9) ---
#
# Driven through a real JobContext over a real store, not the fake: the recorded
# ``sha256`` lives in the store's attachment manifest, and these pin the outcome
# (attachment-projection: "the bytes are checked against it") wherever it is checked.

_HTML = b"<html><body><h1>Deck</h1><p>hello world</p></body></html>"


def _real_world(tmp_path: Path) -> tuple[JobContext, str, Path]:
    """A kernel vault holding a pending ``artifact`` whose source is ``_HTML``; returns its stored copy."""
    v = build_vault(tmp_path, pack="kernel")
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    router = EntityRouter(vault_root=v.root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    ctx = JobContext(
        entity_router=router,
        graph_router=GraphRouter(graph=v.graph, validation=validation, vault=v.root),
        meta_router=object(),  # type: ignore[arg-type]
    )
    drop = tmp_path / "drop" / "deck.html"
    drop.parent.mkdir()
    drop.write_bytes(_HTML)
    ref = run(router.create(type_="artifact", title="Deck", attach=Attach(local_file=str(drop), role="source"))).ref
    projection = ctx.read(ref=ref).meta.projection
    assert projection is not None
    assert projection.status == "pending"
    (stored,) = (p for p in v.root.rglob("deck.html") if p != drop)
    return ctx, ref, stored


def test_a_pointer_file_standing_in_for_the_source_is_not_projected(tmp_path: Path) -> None:
    """attachment-projection: a source whose bytes miss the manifest's recorded ``sha256`` —
    an unfetched LFS pointer — fails ``attachment_unverified`` and leaves the region alone."""
    ctx, ref, stored = _real_world(tmp_path)
    stored.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"a" * 64 + b"\nsize 58\n")
    body_before = ctx.read(ref=ref).body

    result = project_attachment.run(ctx, {"node_uris": [f"kay://entity/{ref}"]})

    assert result["results"][0] == {"uri": f"kay://entity/{ref}", "projected": False, "reason": "attachment_unverified"}
    after = ctx.read(ref=ref)
    assert after.meta.projection is not None
    assert (after.meta.projection.status, after.meta.projection.reason) == ("failed", "attachment_unverified")
    assert after.body == body_before  # the managed region is untouched
    assert PROJECTION_START not in after.body


def test_matching_bytes_are_projected(tmp_path: Path) -> None:
    ctx, ref, _stored = _real_world(tmp_path)

    result = project_attachment.run(ctx, {"node_uris": [f"kay://entity/{ref}"]})

    assert result["results"][0]["status"] == "done"
    after = ctx.read(ref=ref)
    assert after.meta.projection is not None
    assert after.meta.projection.status == "done"
    assert "hello world" in after.body.lower()
