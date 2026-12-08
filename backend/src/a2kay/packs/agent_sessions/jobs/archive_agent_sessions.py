"""archive-agent-sessions: puts every agent session, compressed and named by its hash, into an object store.

Claude Code CLI, Claude Desktop and Codex sessions on this machine, and on each machine listed under ``sources`` (a mounted
folder, no a2kay there), become one
immutable ``tar.zst`` per session state. It never deletes or edits a source, and it is safe to repeat or kill: the
store keeps an object once, and a run that stopped midway leaves its remaining sessions for the next. Off until the
job's config file names a ``store`` (see ``config.py``).
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from a2kay.packs.agent_sessions.archive import run_archive
from a2kay.packs.agent_sessions.config import ArchiveConfig, open_store
from a2kay.packs.agent_sessions.sources import UnavailableSourceError, discover_all

__a2kay_job__: dict[str, Any] = {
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


def run(ctx: Any, args: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG001 - scheduled only; no triggers, so `args` is always empty
    config: ArchiveConfig = ctx.config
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
