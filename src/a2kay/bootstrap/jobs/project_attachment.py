"""project-attachment — writes the Markdown projection of every attachment waiting for one (ADR 0054).

Projection is per attachment and blind to the entity's kind: a doc's deck, a source's PDF and
an inbox item's dropped file are projected alike. Storing an attachment a converter can read
records ``projection: {status: pending}`` on its manifest entry; this job converts it, outside
the write path, and writes ``{name}.md`` beside it through the spoke-only ``write_projection``.
It is wired two ways:

- **reactive:** triggered on any create or update; the change bus hands it the changed
  ``node_uris``, and an entity with nothing pending is a clean no-op.
- **backstop:** a ``schedule`` sweep over ``ctx.graph.pending()``, every entity still holding a
  pending attachment (a crash, a migrated vault, a run that timed out).

For each pending attachment it gets the bytes with ``ctx.attachment`` (bounded by the store
cap), checks them against the recorded ``sha256`` (an unfetched LFS pointer holds the name and
none of the content), converts them through the ``project`` seam and records the result.
``write_projection`` publishes no change event, so the job is never re-fired by its own output.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx
    from a2kay.wire.models import AttachmentInfo


__a2kay_job__ = {
    "name": "project-attachment",
    "schedule": "1h",
    "triggers": ["*.created", "*.updated"],
    "timeout_seconds": 300,
}


def _changed(args: object) -> list[str]:
    """The changed entities a triggered run was handed (`node_uris`)."""
    many = cast("dict[str, object]", args).get("node_uris") if isinstance(args, dict) else None
    return [str(u) for u in cast("list[object]", many) if u] if isinstance(many, list) else []


def run(ctx: JobCtx, args: dict[str, Any]) -> dict[str, Any]:
    import hashlib  # noqa: PLC0415 — kept local to the sandboxed job
    import tempfile  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from a2kay.services.projection import project, render  # noqa: PLC0415

    def _one(ref: str, found: AttachmentInfo) -> dict[str, Any]:
        name, sha = found.name, found.sha256
        source = ctx.attachment(ref=ref, name=name)
        data = source.bytes or b""
        # An entry recorded before hashes were has nothing to check against.
        if sha is not None and hashlib.sha256(data).hexdigest() != sha:
            ctx.write_projection(ref=ref, name=name, sha256=sha, status="failed", reason="attachment_unverified")
            return {"ref": ref, "name": name, "status": "failed", "reason": "attachment_unverified"}
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / name
            path.write_bytes(data)
            result = project(path)
        status = "failed" if result.fidelity == "failed" else "done"
        ctx.write_projection(
            ref=ref,
            name=name,
            sha256=sha,
            status=status,
            text=render(result) if status == "done" else None,
            engine=result.engine,
            fidelity=result.fidelity,
            lost=list(result.lost),
            reason=(", ".join(result.warnings) or None) if status == "failed" else None,
        )
        return {"ref": ref, "name": name, "status": status, "engine": result.engine, "fidelity": result.fidelity}

    def _entity(uri: str) -> list[dict[str, Any]]:
        ref = uri.removeprefix("kay://entity/")
        if "/" not in ref:
            return []
        attachments = ctx.read(ref=ref).meta.attachments
        return [_one(ref, a) for a in attachments if a.projection is not None and a.projection.status == "pending"]

    uris = _changed(args)
    if uris:
        return {"mode": "reactive", "results": [r for u in uris for r in _entity(u)]}
    rows = [cast("dict[str, object]", r) for r in ctx.graph.pending() or [] if isinstance(r, dict)]
    return {"mode": "backstop", "results": [r for row in rows if row.get("uri") for r in _entity(str(row["uri"]))]}
