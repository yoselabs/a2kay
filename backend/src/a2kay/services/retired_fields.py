from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType


def refuse_retired_fields(schema: EntityType | None, fields: Mapping[str, object]) -> None:
    for spec in schema.fields if schema is not None else ():
        if spec.retired is not None and spec.name in fields:
            msg = f"{spec.name} is retired on {schema.name if schema else ''}: {spec.retired}; an existing {spec.name} stays readable"
            raise InvalidArgumentError(msg, hint=spec.retired)
