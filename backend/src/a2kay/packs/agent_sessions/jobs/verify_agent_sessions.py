"""verify-agent-sessions: weekly, downloads a random sample of the archive and checks it reads back whole.

A snapshot that does not (rotted bytes, a short upload, a file the manifest lists but the tar lacks, bytes that differ from
a source that never changed) fails the run, and a failed job opens the owner's failure ask: the archive is the only copy of
sessions the machine may already have cleaned up, so this is not a log line. Shares the archive job's config.
"""

from __future__ import annotations

import random
import shutil
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, cast

from a2kay.packs.agent_sessions.config import ArchiveConfig, open_store
from a2kay.packs.agent_sessions.discover import discover_sessions
from a2kay.packs.agent_sessions.verify import ArchiveCorruptError, corrupt_message, run_verify

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.config import PackCtx

__a2kay_job__: dict[str, object] = {
    "name": "verify-agent-sessions",
    "kinds": [],
    "needs": ["config"],
    "schedule": "7d",
    "triggers": [],
    "timeout_seconds": 1800,
}
__a2kay_config__ = ArchiveConfig
__a2kay_config_job__ = "archive-agent-sessions"


def run(ctx: PackCtx, args: dict[str, object]) -> dict[str, object]:  # noqa: ARG001 - scheduled only; no triggers, so `args` is always empty
    config = cast("ArchiveConfig", ctx.config)  # the job declared `__a2kay_config__ = ArchiveConfig`
    if config.store is None:
        return {"skipped": "no store configured"}
    found = discover_sessions(
        claude_home=config.claude_home, desktop_dir=config.desktop_dir, seed_dir=config.seed_dir, codex_home=config.codex_home
    )
    sessions = {s.id: s for s in found}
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
