"""Job execution substrate (ADR 0018, revised — a2kay-jobs).

Jobs are single-file scripts in ``.a2kay/jobs/`` that run under a2kay's own
interpreter (no uv / PEP 723 isolation in v0.1) inside a trusted subprocess, and
reach the validated surface + LLM through an in-process ``ctx`` harness.
"""

from __future__ import annotations

from a2kay.services.jobs.history import RunHistoryStore, RunRow
from a2kay.services.jobs.manifest import JobMeta, JobRecord, discover
from a2kay.services.jobs.runner import JobRunResult, run_job
from a2kay.services.jobs.trust import TrustStore

__all__ = [
    "JobMeta",
    "JobRecord",
    "JobRunResult",
    "RunHistoryStore",
    "RunRow",
    "TrustStore",
    "discover",
    "run_job",
]
