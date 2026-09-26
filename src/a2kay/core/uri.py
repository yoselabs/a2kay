"""kay:// URI scheme — opaque, stable references between entities.

Form: ``kay://entity/<type>/<id>``. ``type`` and ``id`` are URL-unsafe-free
slugs (lowercase, hyphens). Path segments beyond ``id`` are reserved. The
``<type>`` segment embeds the entity type's VALUE (e.g. ``project``), so the
emitted string carries the classifier value, not the classifier's name.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

from a2kay.core.typed_errors import A2KayError

if TYPE_CHECKING:
    from a2effect import ErrorKind

SCHEME = "kay"

#: The derived-node type for a reified statement (reify-statements D5). Not a
#: registered ontology kind — it has no file_pattern and is projected by the
#: indexer, never authored.
STATEMENT_TYPE = "statement"
_TYPE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_URI_RE = re.compile(r"^kay://entity/(?P<type_>[^/]+)/(?P<id>[^/]*)$")


class URIError(A2KayError, ValueError):
    """Raised when a type or id cannot form a kay:// address.

    ``input``: the value came from a caller — a verb's ``type``/``id`` or a link's
    anchor — so a bad one is the caller's mistake, not a bug. Still a ``ValueError``,
    so a reader that skips unaddressable text keeps catching it.
    """

    kind: ClassVar[ErrorKind] = "input"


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
            raise URIError(msg)
        canonical = canonical_id(self.id)
        if not _ID_RE.match(canonical):
            msg = f"not a kay entity id: {self.id!r}"
            raise URIError(msg)
        object.__setattr__(self, "id", canonical)

    def __str__(self) -> str:
        return f"{SCHEME}://entity/{self.type}/{self.id}"


def ref(type_: str, id_: object) -> EntityURI:
    """The address of ``(type, id)`` for an id that may not be a string yet.

    Frontmatter ``id: 85`` parses as an ``int``; :class:`EntityURI` takes the string.
    Canonicalizing and checking happen in the constructor either way.
    """
    return EntityURI(type=type_, id=str(id_))


def parse_anchor(text: str) -> EntityURI:
    """The address a ``type/id`` link anchor names (``research/0152`` → research 152).

    The anchor is the tail of the entity uri, so the same grammar decides: a bare id, an
    uppercase type or an id with a second slash raises :class:`URIError`.
    """
    type_, sep, id_ = text.partition("/")
    if not sep:
        msg = f"not a type/id anchor: {text!r}"
        raise URIError(msg)
    return EntityURI(type=type_, id=id_)


def statement_uri(subject_uri: str, content: str) -> str:
    """Deterministic URI for a statement reified from ``subject_uri``'s frontmatter.

    Identity is a pure function of ``(subject_uri, content)`` (reify-statements D8),
    so a re-projection over an unchanged subject yields the identical URI — no orphan,
    no duplicate — while an edited ``content`` yields a new identity (the old node is
    swept by owner-scoped cleanup). ``content`` is normalized (stripped) before hashing,
    matching the human identity of the statement; the digest is the leading 16 hex chars
    of SHA-256 (URI-safe, collision-negligible at claim volume).
    """
    digest = hashlib.sha256(f"{subject_uri}\n{content.strip()}".encode()).hexdigest()[:16]
    return str(EntityURI(type=STATEMENT_TYPE, id=digest))


def parse(s: str) -> EntityURI:
    """Parse a string into ``EntityURI``."""
    match = _URI_RE.match(s)
    if not match:
        msg = f"not a kay entity URI: {s!r}"
        raise URIError(msg)
    return EntityURI(type=match["type_"], id=match["id"])  # checks both parts


def canonical_id(raw: object) -> str:
    """Canonical identity form of an id — numeric ids are padding-insensitive.

    User decision (2026-07-04): a2kay's numeric ids are incremental integers, so
    an all-digit id collapses to its unpadded integer form (``"085"`` → ``"85"``).
    A folder's zero-padding (``Projects/085-x``) and the frontmatter's bare integer
    (``id: 85``) are therefore the **same** identity, and both ``[[85]]`` and
    ``[[085]]`` resolve to it. A non-numeric id — a slug (``"morgan"``) or a
    letter-prefixed id (``"P095"``) — is returned exact: a letter-bearing id is a
    distinct, non-standard identity, surfaced by ``id_mismatches`` rather than
    silently equated to a bare number.
    """
    s = str(raw).strip()
    return str(int(s)) if s.isdigit() else s
