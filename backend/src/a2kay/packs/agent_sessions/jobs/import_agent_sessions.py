from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.packs.agent_sessions.config import ArchiveConfig, open_store
from a2kay.packs.agent_sessions.importer import run_import
from a2kay.packs.agent_sessions.sources import discover_all

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.importer import ImportCtx

__a2kay_job__: dict[str, object] = {
    "name": "import-agent-sessions",
    "claim": False,
    "kinds": ["conversation"],
    "needs": ["config"],
    "schedule": "1h",
    "triggers": [],
    "timeout_seconds": 1800,
}
__a2kay_config__ = ArchiveConfig
__a2kay_config_job__ = "archive-agent-sessions"


def run(ctx: ImportCtx, args: dict[str, object]) -> dict[str, object]:  # noqa: ARG001
    config = cast("ArchiveConfig", ctx.config)
    if config.store is None:
        return {"skipped": "no store configured"}
    sessions, unavailable = discover_all(config)
    report = run_import(sessions, ctx=ctx, store=open_store(config.store), config=config, state_dir=config.state_dir)
    return {**vars(report), "unavailable": unavailable}
