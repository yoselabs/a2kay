from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from typing import TYPE_CHECKING, cast

from a2kay.core.entity import SERVER_OWNED
from a2kay.core.link import Link

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


_STAMPS: frozenset[str] = frozenset({"arrived_at"})


def create_fingerprint(
    type_: str, parent: str | None, fields: Mapping[str, object], body: str | None, attachments: Sequence[str] = ()
) -> str:
    canonical = {
        "type": type_,
        "parent": parent or "",
        "fields": {k: _canonical(v) for k, v in sorted(fields.items()) if k not in SERVER_OWNED and k not in _STAMPS and v is not None},
        "body": _body(body),
        "attachments": sorted(attachments),
    }
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _canonical(value: object) -> object:  # noqa: PLR0911
    if isinstance(value, Link):
        return value.anchor
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, dict):
        mapping = cast("dict[object, object]", value)
        return {str(k): _canonical(v) for k, v in sorted(mapping.items(), key=lambda kv: str(kv[0])) if v is not None}
    if isinstance(value, list):
        return _members(cast("list[object]", value))
    if isinstance(value, tuple):
        return _members(cast("tuple[object, ...]", value))
    if isinstance(value, str | int | float | bool):
        return value
    return str(value)


def _members(values: Sequence[object]) -> list[object]:
    return sorted((_canonical(v) for v in values), key=lambda m: json.dumps(m, sort_keys=True, ensure_ascii=False))


def _body(body: str | None) -> str:
    if not body:
        return ""
    return "\n".join(line.rstrip() for line in body.replace("\r\n", "\n").split("\n")).strip()


__all__ = ["create_fingerprint"]
