"""A retired field stays readable and is refused on write; the refusal names its successor (L6, ADR 0075)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from collections.abc import Mapping

#: kind -> {retired field: the field a writer uses now}
RETIRED_FIELDS: dict[str, dict[str, str]] = {"task": {"sources": "derived_from"}}


def refuse_retired_fields(kind: str, fields: Mapping[str, Any]) -> None:
    """Refuse a write that names a retired field of ``kind``; reading it is untouched."""
    for name, successor in RETIRED_FIELDS.get(kind, {}).items():
        if name in fields:
            msg = f"{name} is retired on {kind}: write {successor} instead; an existing {name} stays readable"
            raise InvalidArgumentError(msg, hint=f"put the link in {successor}")
