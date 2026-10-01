"""Sample loopback job: a self-contained create -> read -> update over `ctx`.

This is the first real job exercising the internal spoke. When the runner spawns
it from inside a live ``serve`` (LoopbackCtx), every ``ctx`` call funnels back
through the one single-writer core over the UDS — this subprocess opens no store
of its own. Under a standalone ``admin run_job`` the same code runs against an
in-process DirectCtx instead. Either way ``run(ctx)`` is unchanged.

Copy this file into a vault's jobs dir (and trust the vault) to run it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx


__a2kay_job__ = {"name": "loopback-proof", "timeout_seconds": 60}


def run(ctx: JobCtx) -> dict[str, Any]:
    type_, id_ = "project", "777"

    # Write: create an entity. In loopback mode this round-trips over the spoke
    # and lands through the core while serve still holds the DuckDB.
    created = ctx.create(type_=type_, id_=id_, slug="loopback-proof", frontmatter={"title": "Loopback Proof"})

    # Read: fetch it back; frontmatter stays a dict (re-hydrated to the same model).
    fetched = ctx.read(type_=type_, id_=id_)

    # Write again: stamp a field, proving repeated writes serialize through the core.
    updated = ctx.update(type_=type_, id_=id_, version=fetched.version, frontmatter={"extra": {"proven": True}})

    return {
        "uri": created.uri,
        "title": fetched.frontmatter["title"],
        "version": updated.version,
    }
