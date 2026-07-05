"""kay:// URI scheme — opaque, stable references between entities.

Form: ``kay://entity/<type>/<id>``. ``type`` and ``id`` are URL-unsafe-free
slugs (lowercase, hyphens). Path segments beyond ``id`` are reserved. The
``<type>`` segment embeds the entity type's VALUE (e.g. ``project``), so the
emitted string carries the classifier value, not the classifier's name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SCHEME = "kay"
_URI_RE = re.compile(r"^kay://entity/(?P<entity_type>[a-z][a-z0-9_]*)/(?P<id>[A-Za-z0-9._-]+)$")


class URIError(ValueError):
    """Raised when a string is not a valid kay:// URI."""


@dataclass(frozen=True)
class EntityURI:
    entity_type: str
    id: str

    def __str__(self) -> str:
        return f"{SCHEME}://entity/{self.entity_type}/{self.id}"


def build(entity_type: str, id_: str) -> EntityURI:
    """Construct an entity URI; raises ``URIError`` on bad inputs."""
    candidate = f"{SCHEME}://entity/{entity_type}/{id_}"
    return parse(candidate)


def parse(s: str) -> EntityURI:
    """Parse a string into ``EntityURI``."""
    match = _URI_RE.match(s)
    if not match:
        msg = f"not a kay entity URI: {s!r}"
        raise URIError(msg)
    return EntityURI(entity_type=match["entity_type"], id=match["id"])
