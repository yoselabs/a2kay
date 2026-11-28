"""A retired field stays readable and is refused on write; the refusal says what to write instead (L6, ADR 0075)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType


def refuse_retired_fields(schema: EntityType | None, fields: Mapping[str, Any]) -> None:
    """Refuse a write that names a field the kind's file marks ``retired``; reading it is untouched."""
    for spec in schema.fields if schema is not None else ():
        if spec.retired is not None and spec.name in fields:
            msg = f"{spec.name} is retired on {schema.name if schema else ''}: {spec.retired}; an existing {spec.name} stays readable"
            raise InvalidArgumentError(msg, hint=spec.retired)
