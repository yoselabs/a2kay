from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx


__a2kay_job__ = {"name": "loopback-proof", "timeout_seconds": 60}


def run(ctx: JobCtx) -> dict[str, object]:
    type_, id_ = "project", "777"

    created = ctx.create(type_=type_, id_=id_, title="Loopback Proof", body="Written over the spoke.\n")

    fetched = ctx.read(ref=created.ref)

    updated = ctx.update(ref=created.ref, version=fetched.meta.version, fields={"extra": {"proven": True}})

    return {
        "ref": created.ref,
        "title": fetched.title,
        "version": updated.version,
    }
