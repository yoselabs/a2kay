"""archive-agent-sessions: puts every agent session, compressed and named by its hash, into an object store.

Claude Code CLI, Claude Desktop and Codex sessions on this machine, and on each machine listed under ``sources`` (a mounted
folder, no a2kay there), become one
immutable ``tar.zst`` per session state. It never deletes or edits a source, and it is safe to repeat or kill: the
store keeps an object once, and a run that stopped midway leaves its remaining sessions for the next. Off until the
job's config file names a ``store`` (see ``config.py``).
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, cast

from a2kay.packs.agent_sessions.archive import run_archive
from a2kay.packs.agent_sessions.config import ArchiveConfig, open_store
from a2kay.packs.agent_sessions.sources import UnavailableSourceError, discover_all

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.config import PackCtx

__a2kay_job__: dict[str, object] = {
    "name": "archive-agent-sessions",
    "kinds": [],
    "needs": ["config"],
    "schedule": "1h",
    "triggers": [],
    "timeout_seconds": 1800,
    # 4 GiB as a literal (discovery reads this by AST): a long session's snapshot can pass the default 512 MiB write cap.
    "resource_limits": {"file_size_bytes": 4294967296},
}
__a2kay_config__ = ArchiveConfig


def run(ctx: PackCtx, args: dict[str, object]) -> dict[str, object]:  # noqa: ARG001 - scheduled only; no triggers, so `args` is always empty
    config = cast("ArchiveConfig", ctx.config)  # the job declared `__a2kay_config__ = ArchiveConfig`
    if config.store is None:
        return {"skipped": "no store configured"}
    # A folder that matches no shape, or two that are one, raises here: before any work, never a quiet gap in the archive.
    sessions, unavailable = discover_all(config)
    report = run_archive(sessions, store=open_store(config.store), state_dir=config.state_dir, batch=config.batch)
    result = {**vars(report), "sources": dict(Counter(s.machine or "this machine" for s in sessions))}
    if unavailable:  # the rest is archived above; the failure is what tells the owner a source is missing
        msg = f"{'; '.join(unavailable)} -- the other sources were archived: {result}"
        raise UnavailableSourceError(msg)
    return result
