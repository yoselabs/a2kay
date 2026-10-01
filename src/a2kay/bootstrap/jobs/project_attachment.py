"""project-attachment — fills a projecting entity's body from its raw attachment.

The projection job (attachment-projection D4). It runs in the sandboxed job
runtime — never on the write path — and is wired two ways:

- **reactive:** triggered on a projecting kind's create/update (``artifact.created``
  / ``artifact.updated``); the change-bus passes the changed ``node_uri`` as args,
  so the job projects exactly the entity that changed.
- **backstop:** a ``schedule`` sweep re-projects any entity left ``pending`` (a
  crash between mark-pending and completion), enumerated via ``ctx.graph.pending()``.

For each target it: reads the entity, checks it is still ``projection_status:
pending`` (idempotent guard — a ``done`` entity is a clean no-op, which also breaks
the self-trigger loop its own ``ctx.update`` would otherwise cause), locates the
source attachment on disk (read-only), runs the opinionated converter through the
``project`` seam, writes the converted markdown into the machine-exclusive managed
body region via ``ctx.update`` (the INDEXED path → reindex updates the status
column), and sets ``projection_status`` to ``done`` (or ``failed`` + the reason).

Writes funnel through ``ctx.update`` (not ``write_distilled``) so the status column
and search index stay current and the entity remains one addressable note.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from a2kay.jobsdk import JobCtx


__a2kay_job__ = {
    "name": "project-attachment",
    "schedule": "1h",
    "triggers": ["artifact.created", "artifact.updated"],
    "timeout_seconds": 300,
}

# The attachment role that feeds the body. Mirrors ProjectionSpec.source_role's
# default; the mark-pending write only fires for this role, so the job matches it.
_SOURCE_ROLE = "source"


def _source_attachment(frontmatter: dict[str, Any]) -> dict[str, object] | None:
    entries: Sequence[object] = frontmatter.get("attachments") or []
    for raw in entries:
        if not isinstance(raw, dict):
            continue
        entry = cast("dict[str, object]", raw)
        if entry.get("role") == _SOURCE_ROLE and entry.get("name"):
            return entry
    return None


def _sha256(path: Path) -> str:
    import hashlib  # noqa: PLC0415 — kept local to the sandboxed job

    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _source_file(entity_file: Path, frontmatter: dict[str, Any]) -> tuple[Path | None, str]:
    """The source attachment's file, or why there is none to project."""
    from a2kay.core.attachments import attachments_dir  # noqa: PLC0415 — kept local to the sandboxed job

    source = _source_attachment(frontmatter)
    if source is None:
        return None, "no_source_attachment"
    path = attachments_dir(entity_file) / str(source["name"])
    if not path.is_file():
        return None, "attachment_missing"
    # The bytes on disk must be the ones recorded: an unfetched LFS pointer holds the
    # attachment's name and none of its content (attachments-behind-a-blob-store D9).
    recorded = source.get("sha256")
    if isinstance(recorded, str) and _sha256(path) != recorded:
        return None, "attachment_unverified"
    return path, ""


def _changed(args: object) -> list[str]:
    """The changed entities a triggered run was handed (`node_uris`; `node_uri` is the older spelling)."""
    if not isinstance(args, dict):
        return []
    fields = cast("dict[str, object]", args)
    many = fields.get("node_uris")
    if isinstance(many, list):
        return [str(u) for u in cast("list[object]", many) if u]
    one = fields.get("node_uri")
    return [str(one)] if one else []


def run(ctx: JobCtx, args: dict[str, Any]) -> dict[str, Any]:
    import os  # noqa: PLC0415 — kept local to the sandboxed job
    from pathlib import Path  # noqa: PLC0415

    from a2kay.services.projection import project, render_region, replace_region  # noqa: PLC0415

    vault_root = Path(os.environ.get("A2KAY_VAULT", "."))

    def _uri_to_type_id(uri: str) -> tuple[str | None, str | None]:
        # kay://entity/{type}/{id}
        tail = uri.rsplit("/", 2)
        return (tail[-2], tail[-1]) if len(tail) >= 2 else (None, None)

    def _project_one(uri: str) -> dict[str, Any]:
        type_, id_ = _uri_to_type_id(uri)
        if type_ is None or id_ is None:
            return {"uri": uri, "projected": False, "reason": "bad_uri"}
        entity = ctx.read(type_=type_, id_=id_)
        # Idempotent guard: only a pending entity is projected. A done/failed/absent
        # status is a clean no-op — this is also what stops the self-trigger loop the
        # job's own ctx.update would otherwise cause.
        if entity.frontmatter.get("projection_status") != "pending":
            return {"uri": uri, "projected": False, "reason": "not_pending"}
        attachment_path, reason = _source_file(vault_root / entity.path, entity.frontmatter)
        if attachment_path is None:
            ctx.update(
                type_=type_, id_=id_, version=entity.version, frontmatter={"projection_status": "failed", "projection": {"reason": reason}}
            )
            return {"uri": uri, "projected": False, "reason": reason}

        result = project(attachment_path)
        new_body = replace_region(entity.body or "", render_region(result))
        status = "failed" if result.fidelity == "failed" else "done"
        ctx.update(
            type_=type_,
            id_=id_,
            version=entity.version,
            body=new_body,
            frontmatter={
                "projection_status": status,
                "projection": {
                    "engine": result.engine,
                    "fidelity": result.fidelity,
                    "lost": list(result.lost),
                    "warnings": list(result.warnings),
                },
            },
        )
        return {"uri": uri, "projected": True, "status": status, "engine": result.engine, "fidelity": result.fidelity}

    # Reactive path: the change-bus handed us the changed entities (`node_uris`; a
    # single `node_uri` is the older spelling, still read).
    uris = _changed(args)
    if uris:
        return {"mode": "reactive", "results": [_project_one(u) for u in uris]}

    # Backstop sweep: re-project every entity still stuck pending (crash recovery).
    rows: Sequence[object] = ctx.graph.pending() or []
    queued = [cast("dict[str, object]", r) for r in rows if isinstance(r, dict)]
    pending: list[str] = [str(row["uri"]) for row in queued if row.get("uri")]
    return {"mode": "backstop", "results": [_project_one(u) for u in pending]}
