"""The create fingerprint: what makes two creates the same create (mcp-wire-v2 D15, ADR 0090).

An LLM client retries a create after a timeout and sends no request id, so the server
recognises the retry by its content: the kind, the parent, the fields without server-owned
keys and stamps, the body and the bytes of any attachment. The same function runs on both sides of
the check — the create verb over what it is about to write, the graph indexer over what
the vault holds — so it is spelled once, here, and reads a link by what it names
(:attr:`~a2kay.core.link.Link.anchor`), never by its display text.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from typing import TYPE_CHECKING, cast

from a2kay.core.entity import SERVER_OWNED
from a2kay.core.link import Link

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


#: Fields a create stamps with the moment it ran, not content the caller sent: a retry a
#: minute later stamps another value and must still fingerprint as the first create.
_STAMPS: frozenset[str] = frozenset({"arrived_at"})


def create_fingerprint(
    type_: str, parent: str | None, fields: Mapping[str, object], body: str | None, attachments: Sequence[str] = ()
) -> str:
    """A SHA-256 over the create's content; ``attachments`` are the attached bytes' SHA-256s."""
    canonical = {
        "type": type_,
        "parent": parent or "",
        "fields": {k: _canonical(v) for k, v in sorted(fields.items()) if k not in SERVER_OWNED and k not in _STAMPS and v is not None},
        "body": _body(body),
        "attachments": sorted(attachments),
    }
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _canonical(value: object) -> object:  # noqa: PLR0911 — one exit per value kind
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
    """A list is a set of members to a reader of the vault: the same members in another order are the same content."""
    return sorted((_canonical(v) for v in values), key=lambda m: json.dumps(m, sort_keys=True, ensure_ascii=False))


def _body(body: str | None) -> str:
    """The body as a write would compare it: LF line ends, no trailing blanks."""
    if not body:
        return ""
    return "\n".join(line.rstrip() for line in body.replace("\r\n", "\n").split("\n")).strip()


__all__ = ["create_fingerprint"]
