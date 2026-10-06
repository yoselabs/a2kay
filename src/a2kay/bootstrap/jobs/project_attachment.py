"""project-attachment — fills a projecting entity's body from its raw attachment.

The projection job (attachment-projection D4). It runs in the sandboxed job
runtime — never on the write path — and is wired two ways:

- **reactive:** triggered on a projecting kind's create/update (``artifact.created``
  / ``artifact.updated``); the change-bus passes the changed ``node_uris`` as args,
  so the job projects exactly the entity that changed.
- **backstop:** a ``schedule`` sweep re-projects any entity left ``pending`` (a
  crash between mark-pending and completion), enumerated via ``ctx.graph.pending()``.

For each target it: reads the entity, checks its ``meta.projection`` is still
``pending`` (idempotent guard — a ``done`` entity is a clean no-op, which also breaks
the self-trigger loop its own ``ctx.update`` would otherwise cause), gets the source
attachment's bytes with ``ctx.attachment`` (bounded by the attachment store cap, never
read from disk by path), runs the opinionated converter through the ``project`` seam,
writes the converted markdown into the machine-exclusive managed body region via
``ctx.update`` (the INDEXED path → reindex updates the status column), and records the
projection ``done`` (or ``failed`` + the reason) through ``update``'s spoke-only
``projection``.

Writes funnel through ``ctx.update`` (not ``write_distilled``) so the status column
and search index stay current and the entity remains one addressable note.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.jobsdk import JobCtx
    from a2kay.wire.models import AttachmentInfo, EntityRead


__a2kay_job__ = {
    "name": "project-attachment",
    "schedule": "1h",
    "triggers": ["artifact.created", "artifact.updated"],
    "timeout_seconds": 300,
}

# The attachment role that feeds the body. Mirrors ProjectionSpec.source_role's
# default; the mark-pending write only fires for this role, so the job matches it.
_SOURCE_ROLE = "source"


def _source(entity: EntityRead) -> AttachmentInfo | None:
    """The entity's source attachment, the one that feeds its body."""
    return next((a for a in entity.meta.attachments if a.role == _SOURCE_ROLE and a.name), None)


def _changed(args: object) -> list[str]:
    """The changed entities a triggered run was handed (`node_uris`)."""
    many = cast("dict[str, object]", args).get("node_uris") if isinstance(args, dict) else None
    return [str(u) for u in cast("list[object]", many) if u] if isinstance(many, list) else []


def run(ctx: JobCtx, args: dict[str, Any]) -> dict[str, Any]:
    import hashlib  # noqa: PLC0415 — kept local to the sandboxed job
    import tempfile  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from a2kay.services.projection import project, render_region, replace_region  # noqa: PLC0415

    def _fail(ref: str, entity: EntityRead, uri: str, reason: str) -> dict[str, Any]:
        ctx.update(ref=ref, version=entity.meta.version, projection={"status": "failed", "reason": reason})
        return {"uri": uri, "projected": False, "reason": reason}

    def _project_one(uri: str) -> dict[str, Any]:
        ref = uri.removeprefix("kay://entity/")
        if "/" not in ref:
            return {"uri": uri, "projected": False, "reason": "bad_uri"}
        entity = ctx.read(ref=ref, section="*")  # the whole body: it is rewritten below
        # Idempotent guard: only a pending entity is projected. A done/failed/absent
        # status is a clean no-op — this is also what stops the self-trigger loop the
        # job's own ctx.update would otherwise cause.
        if entity.meta.projection is None or entity.meta.projection.status != "pending":
            return {"uri": uri, "projected": False, "reason": "not_pending"}
        found = _source(entity)
        if found is None:
            return _fail(ref, entity, uri, "no_source_attachment")
        name = found.name
        source = ctx.attachment(ref=ref, name=name)
        # The bytes must be the ones recorded: an unfetched LFS pointer holds the
        # attachment's name and none of its content (attachments-behind-a-blob-store D9).
        if found.sha256 is not None and hashlib.sha256(source.bytes or b"").hexdigest() != found.sha256:
            return _fail(ref, entity, uri, "attachment_unverified")
        with tempfile.TemporaryDirectory() as scratch:
            attachment_path = Path(scratch) / name
            attachment_path.write_bytes(source.bytes or b"")
            result = project(attachment_path)
        new_body = replace_region(entity.body or "", render_region(result))
        status = "failed" if result.fidelity == "failed" else "done"
        ctx.update(
            ref=ref,
            version=entity.meta.version,
            body=new_body,
            projection={
                "status": status,
                "engine": result.engine,
                "fidelity": result.fidelity,
                "lost": list(result.lost),
                "warnings": list(result.warnings),
            },
        )
        return {"uri": uri, "projected": True, "status": status, "engine": result.engine, "fidelity": result.fidelity}

    # Reactive path: the change-bus handed us the changed entities (`node_uris`).
    uris = _changed(args)
    if uris:
        return {"mode": "reactive", "results": [_project_one(u) for u in uris]}

    # Backstop sweep: re-project every entity still stuck pending (crash recovery).
    rows: Sequence[object] = ctx.graph.pending() or []
    queued = [cast("dict[str, object]", r) for r in rows if isinstance(r, dict)]
    pending: list[str] = [str(row["uri"]) for row in queued if row.get("uri")]
    return {"mode": "backstop", "results": [_project_one(u) for u in pending]}
