from __future__ import annotations

from typing import cast


def declared_fields(raw: dict[str, object]) -> list[dict[str, object]]:
    fields = raw.get("fields")
    if not isinstance(fields, (list, tuple)):
        return []
    return [cast("dict[str, object]", f) for f in cast("list[object]", fields) if isinstance(f, dict)]
