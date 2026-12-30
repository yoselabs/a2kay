from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.core.typed_errors import NotFoundError, PrivateWithheldError, RestrictedError
from a2kay.services.jobs.failure_asks import ensure_failure_ask, record_failure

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
    many = cast("dict[str, object]", args).get("node_uris") if isinstance(args, dict) else None
    return [str(u) for u in cast("list[object]", many) if u] if isinstance(many, list) else []


def run(ctx: JobCtx, args: dict[str, object]) -> dict[str, object]:
    import hashlib  # noqa: PLC0415
    import tempfile  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from a2kay.vaultfiles.projection import project, render  # noqa: PLC0415

    def _one(ref: str, found: AttachmentInfo) -> dict[str, object]:
        name, sha = found.name, found.sha256
        source = ctx.attachment(ref=ref, name=name)
        data = source.bytes or b""
        if sha is not None and hashlib.sha256(data).hexdigest() != sha:
            ctx.write_projection(ref=ref, name=name, sha256=sha, status="failed", reason="attachment_unverified")
            return {"ref": ref, "name": name, "status": "failed", "reason": "attachment_unverified"}
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / name
            path.write_bytes(data)
            result = project(path)
        status = "failed" if result.fidelity == "failed" else "done"
        if status == "failed":
            record_failure("project-attachment", {"ref": ref, "attachment": name, "warnings": list(result.warnings)})
        ctx.write_projection(
            ref=ref,
            name=name,
            sha256=sha,
            status=status,
            text=render(result) if status == "done" else None,
            engine=result.engine,
            fidelity=result.fidelity,
            lost=list(result.lost),
            reason="conversion_failed" if status == "failed" else None,
        )
        return {"ref": ref, "name": name, "status": status, "engine": result.engine, "fidelity": result.fidelity}

    def _entity(uri: str) -> list[dict[str, object]]:
        ref = uri.removeprefix("kay://entity/")
        if "/" not in ref:
            return []
        try:
            attachments = ctx.read(ref=ref).meta.attachments
            return [_one(ref, a) for a in attachments if a.projection is not None and a.projection.status == "pending"]
        except NotFoundError:
            return []
        except (RestrictedError, PrivateWithheldError) as exc:
            ensure_failure_ask(ctx, "project-attachment", exc)
            return []

    uris = _changed(args)
    if uris:
        return {"mode": "reactive", "results": [r for u in uris for r in _entity(u)]}
    rows = [r for r in ctx.graph.pending() or [] if isinstance(r, dict)]
    return {"mode": "backstop", "results": [r for row in rows if row.get("uri") for r in _entity(str(row["uri"]))]}
