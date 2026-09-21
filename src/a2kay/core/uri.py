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

SCHEME = "kay"

#: The derived-node type for a reified statement (reify-statements D5). Not a
#: registered ontology kind — it has no file_pattern and is projected by the
#: indexer, never authored.
STATEMENT_TYPE = "statement"
_URI_RE = re.compile(r"^kay://entity/(?P<type_>[a-z][a-z0-9_]*)/(?P<id>[A-Za-z0-9._-]+)$")


class URIError(ValueError):
    """Raised when a string is not a valid kay:// URI."""


@dataclass(frozen=True)
class EntityURI:
    type: str
    id: str

    def __str__(self) -> str:
        return f"{SCHEME}://entity/{self.type}/{self.id}"


def ref(type_: str, id_: object) -> EntityURI:
    """The canonical address of ``(type, id)`` — the one way to name an entity.

    Canonicalizes the id on construction (ADR 0032), so a padded ``0042`` and a bare
    ``42`` name the same entity from the moment the value enters a2kay. Four sites each
    used to remember :func:`canonical_id` separately, and one of them did not: ``create``
    built its result uri from the raw value, so a ``{n:04}`` type returned a uri naming a
    node the graph did not contain — and the graph half of create's own id-collision
    guard could therefore never fire.
    """
    return EntityURI(type=type_, id=canonical_id(id_))


def build(type_: str, id_: str) -> EntityURI:
    """Construct an entity URI; raises ``URIError`` on bad inputs."""
    candidate = f"{SCHEME}://entity/{type_}/{id_}"
    return parse(candidate)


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
    return EntityURI(type=match["type_"], id=match["id"])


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
