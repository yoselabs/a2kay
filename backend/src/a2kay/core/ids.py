from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from partial_time import interval

from a2kay.core.vault.slug import word_slugify

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType


def dated_id(schema: EntityType, fields: Mapping[str, object]) -> str | None:
    for name in schema.time_fields:
        moment = _moment(fields.get(name))
        if moment is None:
            continue
        if schema.id.type == "date":
            return moment.strftime("%Y-%m-%d")
        return moment.astimezone(UTC).strftime("%Y-%m-%d_%H-%M-%SZ")
    return None


def dated_folder(schema: EntityType, fields: Mapping[str, object]) -> tuple[str, str] | None:
    for name in schema.time_fields:
        moment = _moment(fields.get(name))
        if moment is not None:
            return f"{moment.year:04d}", f"{moment.month:02d}"
    return None


_SHAPES: dict[str, re.Pattern[str]] = {
    "number": re.compile(r"\d+"),
    "date": re.compile(r"(?P<at>\d{4}-\d{2}-\d{2})(-\d+)?"),
    "instant": re.compile(r"(?P<at>\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})Z(-\d+)?"),
}
_FORMS = {"date": "%Y-%m-%d", "instant": "%Y-%m-%d_%H-%M-%S"}
_SPELLED = {
    "number": "a number (1, 42)",
    "slug": "lowercase words joined by hyphens (harbor-migration)",
    "date": "the day, YYYY-MM-DD (2026-09-30)",
    "instant": "the start instant in UTC, YYYY-MM-DD_HH-MM-SSZ (2026-09-30_15-30-00Z)",
}


def id_problem(schema: EntityType, id_: str) -> str | None:
    kind = schema.id.type
    if kind == "given":
        return None
    if kind == "slug":
        fits = id_ == word_slugify(id_, max_length=len(id_) + 1, fallback="")
    else:
        match = _SHAPES[kind].fullmatch(id_)
        fits = match is not None and (kind == "number" or _real(match["at"], _FORMS[kind]))
    if fits:
        return None
    minted = f"; leave it out and one is minted from {' or '.join(schema.time_fields)}" if kind in _FORMS and schema.time_fields else ""
    named = f"{schema.name} is named by {_SPELLED[kind]}{minted}"
    return f"id: {id_!r} does not fit — {named}; put anything else in a field or an alias"


def _real(text: str, form: str) -> bool:
    try:
        datetime.strptime(text, form)  # noqa: DTZ007
    except ValueError:
        return False
    return True


def _partial_start(text: str) -> datetime | None:
    span = interval(text)
    return span[0] if span is not None else None


def _moment(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip())
        except ValueError:
            parsed = _partial_start(value.strip())
            if parsed is None:
                return None
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    return None


__all__ = ["dated_folder", "dated_id", "id_problem"]
