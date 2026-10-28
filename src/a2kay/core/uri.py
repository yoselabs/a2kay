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
from typing import TYPE_CHECKING

from a2kay.core.typed_errors import InvalidArgumentError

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
        """The ref the wire names the entity by: ``type/id``."""
        return f"{self.type}/{self.id}"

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
    uppercase type or an id with a second slash raises ``invalid_argument``.
    """
    type_, sep, id_ = text.partition("/")
    if not sep:
        msg = f"not a type/id anchor: {text!r}"
        raise InvalidArgumentError(msg, details={"argument": "ref", "value": text})
    return EntityURI(type=type_, id=id_)


def inline_uri(kind: str, owner_uri: str, identity: str) -> str:
    """Deterministic URI for an item stored inline in ``owner_uri``'s frontmatter (ADR 0038).

    ``identity`` is the item's ``id`` when it authors one, else its key value (see
    ``graph_inline_index``). A pure function of owner and identity, so re-indexing an
    unchanged owner yields the same URI — no orphan, no duplicate — and a changed
    identity yields a new one (the old node is swept with its owner's). ``identity`` is
    stripped before hashing; the digest is the leading 16 hex chars of SHA-256
    (URI-safe, collision-negligible at item volume).
    """
    digest = hashlib.sha256(f"{owner_uri}\n{identity.strip()}".encode()).hexdigest()[:16]
    return str(EntityURI(type=kind, id=digest))


def parse(s: str) -> EntityURI:
    """Parse a string into ``EntityURI``."""
    match = _URI_RE.match(s)
    if not match:
        msg = f"not a kay entity URI: {s!r}"
        raise InvalidArgumentError(msg, details={"argument": "uri", "value": s})
    return EntityURI(type=match["type_"], id=match["id"])  # checks both parts


def canonical_id(raw: object) -> str:
    """Canonical identity form of an id — numeric ids are padding-insensitive.

    User decision (2026-07-04): a2kay's numeric ids are incremental integers, so
    an all-digit id collapses to its unpadded integer form (``"085"`` → ``"85"``).
    A folder's zero-padding (``Projects/085-x``) and the frontmatter's bare integer
    (``id: 85``) are therefore the **same** identity, and both ``[[85]]`` and
    ``[[085]]`` resolve to it. A non-numeric id — a slug (``"morgan"``) or a
    letter-prefixed id (``"P095"``) — is returned exact: a letter-bearing id is a
    distinct, non-standard identity, kept distinct rather than
    silently equated to a bare number.
    """
    s = str(raw).strip()
    return str(int(s)) if s.isdigit() else s


def resolution_key(text: str) -> str:
    """The form a link's text is matched in (edge-lifecycle).

    One normalizer, used for what a link NAMES and for what a node ANSWERS TO
    (:func:`node_keys`), so resolving a link and unbinding it when a target changes can
    never disagree about whether a text matches:

    - a ``type/id`` anchor → its canonical ``type/id`` (``person/012`` → ``person/12``);
    - an all-digit id → unpadded (``085`` → ``85``);
    - anything else → the stripped text, literally.
    """
    stripped = text.strip()
    try:
        anchor = parse_anchor(stripped)
    except InvalidArgumentError:
        return canonical_id(stripped)
    return f"{anchor.type}/{anchor.id}"


#: The kind of the owner's identity kernel; never a link target by name.
IDENTITY_KIND = "profile"


def node_keys(type_: str, id_: str, title: str | None, aliases: Iterable[str] = (), legal_name: str | None = None) -> frozenset[str]:
    """Every key a node answers to: its ``type/id``, its id, title, aliases and legal name.

    Each goes through :func:`resolution_key`, the same function a link's text does.

    The identity profile answers only to its address and id (``profile/me``, ``me``): it carries the owner's name
    like the owner's person entity does, and a link by that name means the person.
    """
    if type_ == IDENTITY_KIND:
        return frozenset(resolution_key(r) for r in (f"{type_}/{id_}", id_))
    raw = [f"{type_}/{id_}", id_, title, *aliases, legal_name]
    return frozenset(resolution_key(r) for r in raw if isinstance(r, str) and r.strip())
