"""The fields a type definition declares, as the mappings the rule checks read."""

from __future__ import annotations

from typing import cast


def declared_fields(raw: dict[str, object]) -> list[dict[str, object]]:
    """The entries of ``raw["fields"]`` that are mappings; none when the key is absent or not a list."""
    fields = raw.get("fields")
    if not isinstance(fields, (list, tuple)):
        return []
    return [cast("dict[str, object]", f) for f in cast("list[object]", fields) if isinstance(f, dict)]
