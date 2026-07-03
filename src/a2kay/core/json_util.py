"""Shared JSON helpers for the DuckDB sidecar stores.

The audit log and the job run-history store both persist a free-form payload as
a JSON column. They share one coercion fallback so the canonical impl lives in a
single place (a2lint RG001/RG002 — no duplicated private helper).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def json_fallback(value: Any) -> Any:
    """Best-effort JSON coercion for objects a payload dict may carry."""
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


__all__ = ["json_fallback"]
