"""Schedule parsing + due check for the job scheduler (job-scheduler, D4).

v0.1 supports **interval** schedules only: ``"30s"``, ``"15m"``, ``"6h"``,
``"1d"`` (a positive integer + a unit). Cron expressions are recognized so the
scheduler can skip-and-log them rather than mis-read them as intervals; cron is
deferred to a later change. Pure stdlib, no dependency.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta

_INTERVAL_RE = re.compile(r"^(\d+)([smhd])$")
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_interval(spec: str | None) -> timedelta | None:
    """Parse ``"30s"``/``"15m"``/``"6h"``/``"1d"`` into a positive timedelta.

    Returns None for an empty/None spec, an unparseable string, a non-positive
    count, or a cron-like expression (use :func:`is_cron_like` to tell the last
    case apart).
    """
    if not spec:
        return None
    token = spec.strip()
    match = _INTERVAL_RE.match(token)
    if match is None:
        return None
    count = int(match.group(1))
    if count <= 0:
        return None
    return timedelta(seconds=count * _UNIT_SECONDS[match.group(2)])


def is_cron_like(spec: str | None) -> bool:
    """True if ``spec`` looks like a cron expression (spaces or cron glyphs).

    Interval strings are single tokens with no spaces or ``*`` / ``/``, so this
    cleanly separates "deferred cron" from "just invalid".
    """
    if not spec:
        return False
    token = spec.strip()
    return " " in token or "*" in token or "/" in token


def is_due(interval: timedelta, last_run_at: datetime | None, now: datetime) -> bool:
    """A job is due if it has never run, or its interval has elapsed since the last run."""
    if last_run_at is None:
        return True
    return now - last_run_at >= interval


__all__ = ["is_cron_like", "is_due", "parse_interval"]
