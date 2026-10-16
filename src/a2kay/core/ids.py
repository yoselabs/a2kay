"""Ids a kind derives rather than mints: a day or a moment, spelled the way a file name holds it (ADR 0050).

``date`` and ``instant`` kinds (a journal, a call) are named by when they happened. A create that
sends no ``id`` takes it from the kind's ``time`` field; the spellings are ``YYYY-MM-DD`` and
``YYYY-MM-DD_HH-MM-SSZ`` (UTC), the ones the file patterns' ``{yyyy}/{mm}`` already read.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType


def dated_id(schema: EntityType, fields: Mapping[str, Any]) -> str | None:
    """The id ``fields`` give a ``date`` or ``instant`` kind through its first non-empty ``time`` field, else ``None``."""
    for name in schema.time_fields:
        moment = _moment(fields.get(name))
        if moment is None:
            continue
        if schema.id.type == "date":
            return moment.strftime("%Y-%m-%d")
        return moment.astimezone(UTC).strftime("%Y-%m-%d_%H-%M-%SZ")
    return None


def _moment(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    return None


__all__ = ["dated_id"]
