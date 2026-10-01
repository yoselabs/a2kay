"""Unit test for the bundled project_attachment job's run(ctx, args) logic.

Drives the job against a fake ctx (recorded reads/updates) with a real on-disk
attachment under ``tmp_path`` (the converter needs a filesystem path). Covers the
reactive path (a pending artifact is projected → managed region + ``done``), the
failed-conversion path (unsupported binary → ``failed`` + entity intact), the
pending-guard (a ``done`` entity is a clean no-op — this is what breaks the
self-trigger loop), and the backstop sweep (enumerates ``ctx.graph.pending()``).

Uses html (trafilatura) / an unsupported extension — never docling — so no ML
model download. Every byte lands under ``tmp_path``.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any, override

from a2kay.bootstrap.jobs import project_attachment
from a2kay.services.projection import PROJECTION_END, PROJECTION_START
from a2kay.wire.models import EntityRead, WriteResult
from tests._helpers import FakeCtxBase

if TYPE_CHECKING:
    from pathlib import Path


def _Read(*, path: str, body: str, frontmatter: dict[str, Any]) -> EntityRead:  # noqa: N802 — reads as the class it replaced
    """The wire model the real `ctx.read` returns, not a shape with three attributes.

    A double that returns its own type is a double the checker cannot compare against
    the thing it stands in for — and `JobCtx` is a Protocol precisely so it can."""
    uri = f"kay://entity/{path}"
    # The read envelope the router builds from the entity's meta (entity-is-fields-and-meta D9).
    meta = {"projection": {"status": frontmatter["projection_status"]}} if "projection_status" in frontmatter else {}
    return EntityRead(uri=uri, type="artifact", id=path, path=path, frontmatter=frontmatter, body=body, version="v1", meta=meta)


class _GraphFacade:
    def __init__(self, pending: list[dict[str, Any]]) -> None:
        self._pending = pending

    def pending(self) -> list[dict[str, Any]]:
        return self._pending


class _FakeCtx(FakeCtxBase):
    """Records reads/updates; ``read`` reflects the latest update's frontmatter/body."""

    def __init__(self, entities: dict[str, EntityRead], pending: list[dict[str, Any]] | None = None) -> None:
        self._entities = entities
        self.graph = _GraphFacade(pending or [])
        self.updated: list[dict[str, Any]] = []

    def _key(self, type_: str, id_: str) -> str:
        return f"kay://entity/{type_}/{id_}"

    @override
    def read(self, *, type_: str, id_: str) -> EntityRead:
        return self._entities[self._key(type_, id_)]

    @override
    def update(self, **kwargs: Any) -> WriteResult:
        self.updated.append(kwargs)
        # Reflect the write back so a re-read sees the new status/body (self-trigger).
        key = self._key(kwargs["type_"], kwargs["id_"])
        entity = self._entities[key]
        fm = {**entity.frontmatter, **(kwargs.get("frontmatter") or {})}
        body = entity.body if kwargs.get("body") is None else kwargs["body"]
        self._entities[key] = _Read(path=entity.path, body=body, frontmatter=fm)
        return WriteResult(uri=key, path=entity.path, version="v2")


def _vault_with_artifact(tmp_path: Path, attachment_name: str, attachment_bytes: bytes) -> tuple[Path, str, EntityRead]:
    """Lay out an artifact entity + its source attachment on disk under tmp_path."""
    vault = tmp_path / "vault"
    entity_rel = "Projects/136-a2kay/artifacts/deck.md"
    entity_path = vault / entity_rel
    entity_path.parent.mkdir(parents=True, exist_ok=True)
    entity_path.write_text("---\ntype: artifact\nid: deck\n---\nhuman note above\n", encoding="utf-8")
    att_dir = vault / "Projects/136-a2kay/artifacts/deck.attachments"
    att_dir.mkdir(parents=True, exist_ok=True)
    (att_dir / attachment_name).write_bytes(attachment_bytes)
    read = _Read(
        path=entity_rel,
        body="human note above\n",
        frontmatter={
            "type": "artifact",
            "id": "deck",
            "projection_status": "pending",
            "attachments": [{"name": attachment_name, "role": "source", "media_type": "text/html"}],
        },
    )
    return vault, entity_rel, read


def test_reactive_projects_html_and_marks_done(tmp_path: Path, monkeypatch: Any) -> None:
    vault, _rel, read = _vault_with_artifact(tmp_path, "deck.html", b"<html><body><h1>Deck</h1><p>hello world</p></body></html>")
    monkeypatch.setenv("A2KAY_VAULT", str(vault))
    ctx = _FakeCtx({"kay://entity/artifact/deck": read})

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["mode"] == "reactive"
    assert result["results"][0]["projected"] is True
    assert result["results"][0]["status"] == "done"
    # Exactly one update: pending → done with the managed region filled.
    update = ctx.updated[-1]
    assert update["frontmatter"]["projection_status"] == "done"
    assert PROJECTION_START in update["body"]
    assert PROJECTION_END in update["body"]
    # Human prose outside the region is preserved.
    assert "human note above" in update["body"]
    assert "hello world" in update["body"].lower()


def test_failed_conversion_marks_failed_and_keeps_entity(tmp_path: Path, monkeypatch: Any) -> None:
    vault, _rel, read = _vault_with_artifact(tmp_path, "mystery.zzz", b"binary noise")
    monkeypatch.setenv("A2KAY_VAULT", str(vault))
    ctx = _FakeCtx({"kay://entity/artifact/deck": read})

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["results"][0]["status"] == "failed"
    assert ctx.updated[-1]["frontmatter"]["projection_status"] == "failed"
    # The entity is still readable (present) after a failed conversion.
    assert ctx.read(type_="artifact", id_="deck").frontmatter["projection_status"] == "failed"


def test_done_entity_is_a_noop_breaking_self_trigger(tmp_path: Path, monkeypatch: Any) -> None:
    vault, _rel, read = _vault_with_artifact(tmp_path, "deck.html", b"<html><body>x</body></html>")
    read.frontmatter["projection_status"] = "done"  # already projected
    read.meta["projection"] = {"status": "done"}
    monkeypatch.setenv("A2KAY_VAULT", str(vault))
    ctx = _FakeCtx({"kay://entity/artifact/deck": read})

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["results"][0]["projected"] is False
    assert result["results"][0]["reason"] == "not_pending"
    assert ctx.updated == [], "a done entity must not be re-written (no self-trigger loop)"


def test_backstop_sweep_projects_all_pending(tmp_path: Path, monkeypatch: Any) -> None:
    vault, _rel, read = _vault_with_artifact(tmp_path, "deck.html", b"<html><body><p>swept</p></body></html>")
    monkeypatch.setenv("A2KAY_VAULT", str(vault))
    ctx = _FakeCtx(
        {"kay://entity/artifact/deck": read},
        pending=[{"uri": "kay://entity/artifact/deck"}],
    )

    # No node_uri in args → backstop sweep enumerates ctx.graph.pending().
    result = project_attachment.run(ctx, {})

    assert result["mode"] == "backstop"
    assert result["results"][0]["status"] == "done"
    assert ctx.updated[-1]["frontmatter"]["projection_status"] == "done"


def test_missing_source_attachment_marks_failed(tmp_path: Path, monkeypatch: Any) -> None:
    vault = tmp_path / "vault"
    entity_rel = "Projects/136-a2kay/artifacts/deck.md"
    (vault / entity_rel).parent.mkdir(parents=True, exist_ok=True)
    (vault / entity_rel).write_text("---\ntype: artifact\nid: deck\n---\n", encoding="utf-8")
    monkeypatch.setenv("A2KAY_VAULT", str(vault))
    read = _Read(
        path=entity_rel,
        body="",
        frontmatter={"type": "artifact", "id": "deck", "projection_status": "pending", "attachments": []},
    )
    ctx = _FakeCtx({"kay://entity/artifact/deck": read})

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["results"][0]["reason"] == "no_source_attachment"
    assert ctx.updated[-1]["frontmatter"]["projection_status"] == "failed"


# --- the source must be the bytes the manifest recorded (attachments-behind-a-blob-store D9) ---

_HTML = b"<html><body><h1>Deck</h1><p>hello world</p></body></html>"


def test_a_pointer_file_standing_in_for_the_source_is_not_projected(tmp_path: Path, monkeypatch: Any) -> None:
    pointer = b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"a" * 64 + b"\nsize 58\n"
    vault, _rel, read = _vault_with_artifact(tmp_path, "deck.html", pointer)
    read.frontmatter["attachments"][0]["sha256"] = hashlib.sha256(_HTML).hexdigest()
    monkeypatch.setenv("A2KAY_VAULT", str(vault))
    ctx = _FakeCtx({"kay://entity/artifact/deck": read})

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["results"][0] == {"uri": "kay://entity/artifact/deck", "projected": False, "reason": "attachment_unverified"}
    update = ctx.updated[-1]
    assert update["frontmatter"] == {"projection_status": "failed", "projection": {"reason": "attachment_unverified"}}
    assert update.get("body") is None  # the managed region is untouched


def test_matching_bytes_are_projected(tmp_path: Path, monkeypatch: Any) -> None:
    vault, _rel, read = _vault_with_artifact(tmp_path, "deck.html", _HTML)
    read.frontmatter["attachments"][0]["sha256"] = hashlib.sha256(_HTML).hexdigest()
    monkeypatch.setenv("A2KAY_VAULT", str(vault))
    ctx = _FakeCtx({"kay://entity/artifact/deck": read})

    result = project_attachment.run(ctx, {"node_uris": ["kay://entity/artifact/deck"]})

    assert result["results"][0]["status"] == "done"
