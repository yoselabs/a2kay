from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core.error_root import InvalidArgumentError

if TYPE_CHECKING:
    from collections.abc import Iterable


SCHEME = "kay"

_TYPE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_URI_RE = re.compile(r"^kay://entity/(?P<type_>[^/]+)/(?P<id>[^/]*)$")


@dataclass(frozen=True)
class EntityURI:
    """The address of one entity, canonical from the moment it exists (ADR 0032).

    Construction checks both parts against the ``kay://`` grammar and canonicalizes the
    id, so a padded ``085`` and a bare ``85`` are the same value and a malformed type is
    refused where it enters. Five construction sites used to each remember
    :func:`canonical_id` separately, and three did not.
    """

    type: str
    id: str

    def __post_init__(self) -> None:
        if not _TYPE_RE.match(self.type):
            msg = f"not a kay entity type: {self.type!r}"
            raise InvalidArgumentError(msg, details={"argument": "type", "value": self.type})
        canonical = canonical_id(self.id)
        if not _ID_RE.match(canonical):
            msg = f"not a kay entity id: {self.id!r}"
            raise InvalidArgumentError(msg, details={"argument": "id", "value": self.id})
        object.__setattr__(self, "id", canonical)

    @property
    def anchor(self) -> str:
        return f"{self.type}/{self.id}"

    def __str__(self) -> str:
        return f"{SCHEME}://entity/{self.type}/{self.id}"


def ref(type_: str, id_: object) -> EntityURI:
    return EntityURI(type=type_, id=str(id_))


def parse_anchor(text: str) -> EntityURI:
    type_, sep, id_ = text.partition("/")
    if not sep:
        msg = f"not a type/id anchor: {text!r}"
        raise InvalidArgumentError(msg, details={"argument": "ref", "value": text})
    return EntityURI(type=type_, id=id_)


def inline_uri(kind: str, owner_uri: str, identity: str) -> str:
    digest = hashlib.sha256(f"{owner_uri}\n{identity.strip()}".encode()).hexdigest()[:16]
    return str(EntityURI(type=kind, id=digest))


def parse(s: str) -> EntityURI:
    match = _URI_RE.match(s)
    if not match:
        msg = f"not a kay entity URI: {s!r}"
        raise InvalidArgumentError(msg, details={"argument": "uri", "value": s})
    return EntityURI(type=match["type_"], id=match["id"])


def canonical_id(raw: object) -> str:
    s = str(raw).strip()
    return str(int(s)) if s.isdigit() else s


def resolution_key(text: str) -> str:
    stripped = text.strip()
    try:
        anchor = parse_anchor(stripped)
    except InvalidArgumentError:
        return canonical_id(stripped)
    return f"{anchor.type}/{anchor.id}"


IDENTITY_KIND = "profile"


def node_keys(type_: str, id_: str, title: str | None, aliases: Iterable[str] = (), legal_name: str | None = None) -> frozenset[str]:
    if type_ == IDENTITY_KIND:
        return frozenset(resolution_key(r) for r in (f"{type_}/{id_}", id_))
    raw = [f"{type_}/{id_}", id_, title, *aliases, legal_name]
    return frozenset(resolution_key(r) for r in raw if isinstance(r, str) and r.strip())
