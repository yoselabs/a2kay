from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, cast

from a2kay.packs.agent_sessions.archive import ArchiveAbortedError, ArchiveRuntime, run_archive
from a2kay.packs.agent_sessions.config import ArchiveConfig, open_store
from a2kay.packs.agent_sessions.sources import UnavailableSourceError, discover_all

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.config import PackCtx

__a2kay_job__: dict[str, object] = {
    "name": "archive-agent-sessions",
    "claim": False,
    "kinds": [],
    "needs": ["config"],
    "schedule": "1h",
    "triggers": [],
    "timeout_seconds": 1800,
    "resource_limits": {"file_size_bytes": 4294967296},
}
__a2kay_config__ = ArchiveConfig


def run(ctx: PackCtx, args: dict[str, object]) -> dict[str, object]:  # noqa: ARG001
    config = cast("ArchiveConfig", ctx.config)
    if config.store is None:
        return {"skipped": "no store configured"}
    unavailable_machines: set[str] = set()
    sessions, unavailable = discover_all(config, unavailable_machines=unavailable_machines)
    aborted = None
    result: dict[str, object] = {}
    try:
        report = run_archive(
            sessions,
            store=open_store(config.store),
            state_dir=config.state_dir,
            batch=config.batch,
            runtime=ArchiveRuntime(unavailable_machines=unavailable_machines),
        )
        result = {**vars(report), "sources": dict(Counter(s.machine or "this machine" for s in sessions))}
    except ArchiveAbortedError as exc:
        aborted = exc
    if aborted is not None:
        if unavailable:
            msg = f"{'; '.join(unavailable)} -- archiving also stopped: {aborted}"
            raise UnavailableSourceError(msg)
        raise aborted
    if unavailable:
        msg = f"{'; '.join(unavailable)} -- the other sources were archived: {result}"
        raise UnavailableSourceError(msg)
    return result
