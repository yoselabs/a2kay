"""archive-agent-sessions: puts every local agent session, compressed and named by its hash, into an object store.

Claude Code CLI and Claude Desktop code sessions (and a seed tree of an older transcript repository) become one
immutable ``tar.zst`` per session state. It never deletes or edits a source, and it is safe to repeat or kill: the
store keeps an object once, and a run that stopped midway leaves its remaining sessions for the next. Off until the
job's config file names a ``store`` (see ``config.py``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.packs.agent_sessions.archive import run_archive
from a2kay.packs.agent_sessions.config import ArchiveConfig, open_store
from a2kay.packs.agent_sessions.discover import discover_sessions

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
    sessions = discover_sessions(
        claude_home=config.claude_home, desktop_dir=config.desktop_dir, seed_dir=config.seed_dir, codex_home=config.codex_home
    )
    report = run_archive(sessions, store=open_store(config.store), state_dir=config.state_dir, batch=config.batch)
    return {**vars(report)}
