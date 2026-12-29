from __future__ import annotations

import random
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, cast

from a2kay.packs.agent_sessions.config import ArchiveConfig, open_store
from a2kay.packs.agent_sessions.sources import discover_all
from a2kay.packs.agent_sessions.verify import ArchiveCorruptError, corrupt_message, run_verify

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.config import PackCtx

__a2kay_job__: dict[str, object] = {
    "name": "verify-agent-sessions",
    "claim": False,
    "kinds": [],
    "needs": ["config"],
    "schedule": "7d",
    "triggers": [],
    "timeout_seconds": 1800,
}
__a2kay_config__ = ArchiveConfig
__a2kay_config_job__ = "archive-agent-sessions"


def run(ctx: PackCtx, args: dict[str, object]) -> dict[str, object]:  # noqa: ARG001
    config = cast("ArchiveConfig", ctx.config)
    if config.store is None:
        return {"skipped": "no store configured"}
    found, _unavailable = discover_all(config)
    sessions = {s.key: s for s in found}
    config.state_dir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="verify-", dir=config.state_dir))
    try:
        store, rng = open_store(config.store), random.SystemRandom()
        report = run_verify(store, sample=config.verify_sample, scratch=scratch, rng=rng, sources=sessions)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if report.corrupt:
        raise ArchiveCorruptError(corrupt_message(report))
    return {**vars(report)}
