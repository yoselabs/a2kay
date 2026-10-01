"""Writing a markdown document that is not an entity — a2kay's own derived files.

An entity is written through the store; a derived file anchored on no entity (the
discovery context overlay, ``.a2kay/context.distilled.md``) has nothing to be stored
under, and is written here, so markdown I/O still has one owner (architecture review 6).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.core import frontmatter_io, version
from a2kay.core.document import Document

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def write_document(path: Path, fields: Mapping[str, Any], body: str) -> str:
    """Write ``fields`` and ``body`` at ``path`` atomically, creating its folder; return its version."""
    doc = Document(frontmatter=dict(fields), body=body)
    path.parent.mkdir(parents=True, exist_ok=True)
    frontmatter_io.write(path, doc)
    return version.compute_version(doc)


__all__ = ["write_document"]
