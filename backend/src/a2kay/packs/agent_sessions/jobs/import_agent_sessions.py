"""import-agent-sessions: one conversation for each archived session a person started.

The readable half of the agent-session archive (``archive-agent-sessions`` is the lossless half). A Claude Code or Claude
Desktop session a person started becomes a ``conversation`` (medium chat, thread = the session id) whose body is a stub: the
owner's first message, the agent's first and last replies and the archive locator for the rest. A record points at the
archived snapshot. A new projection version re-files every conversation once, ``import_batch`` at a time. Sessions a program
drove make none. A session that grew updates its conversation. Off until the config names a store; only archived sessions
are imported.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.packs.agent_sessions.config import ArchiveConfig, open_store
from a2kay.packs.agent_sessions.importer import run_import
from a2kay.packs.agent_sessions.sources import discover_all

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.importer import ImportCtx

__a2kay_job__: dict[str, object] = {
    "name": "import-agent-sessions",
    "kinds": ["conversation"],
    "needs": ["config"],
    "schedule": "1h",
    "triggers": [],
    "timeout_seconds": 1800,
}
# The settings are the archive job's: one place names the store, the folders and the project map.
__a2kay_config__ = ArchiveConfig
__a2kay_config_job__ = "archive-agent-sessions"


def run(ctx: ImportCtx, args: dict[str, object]) -> dict[str, object]:  # noqa: ARG001 - scheduled only; no triggers, so `args` is always empty
    config = cast("ArchiveConfig", ctx.config)  # the job declared `__a2kay_config__ = ArchiveConfig`
    if config.store is None:
        return {"skipped": "no store configured"}
    sessions, unavailable = discover_all(config)  # an unreadable source is the archive job's failure to report; its sessions wait
    report = run_import(sessions, ctx=ctx, store=open_store(config.store), config=config, state_dir=config.state_dir)
    return {**vars(report), "unavailable": unavailable}
