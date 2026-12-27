"""Markdown documents that are not entities, and the format for whoever must handle one.

An entity is written through the store; a file anchored on no entity (a feedback record
under ``.a2kay/feedback/``) has nothing to be stored under, and is written and read here.
The one-shot migrations and the pre-commit gate handle documents that are not (yet)
entities too, and take the format from here as well — so, outside ``core``, only
``a2kay.services.files`` imports the markdown modules (layer-contract, mcp-wire-v2 D12.3).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core import version
from a2kay.core.files import frontmatter_io
from a2kay.core.files.document import Document
from a2kay.core.files.frontmatter_io import FrontmatterError as DocumentError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def write_document(path: Path, fields: Mapping[str, object], body: str) -> str:
    """Write ``fields`` and ``body`` at ``path`` atomically, creating its folder; return its version."""
    doc = Document(frontmatter=dict(fields), body=body)
    path.parent.mkdir(parents=True, exist_ok=True)
    frontmatter_io.write(path, doc)
    return version.compute_version(doc)


def read_fields(path: Path) -> dict[str, object] | None:
    """The frontmatter of the markdown file at ``path``, or ``None`` when it does not parse."""
    try:
        return dict(frontmatter_io.read(path).frontmatter)
    except (frontmatter_io.FrontmatterError, OSError, ValueError):
        return None


def read(path: Path) -> Document:
    """The document at ``path``; raises :class:`DocumentError` when it does not parse."""
    return frontmatter_io.read(path)


def parse(text: str) -> Document:
    """``text`` as a document; raises :class:`DocumentError` when it does not parse."""
    return frontmatter_io.parse(text)


def write(path: Path, doc: Document) -> None:
    """Write ``doc`` at ``path`` atomically, as the vault's markdown."""
    frontmatter_io.write(path, doc)


__all__ = ["Document", "DocumentError", "parse", "read", "read_fields", "write", "write_document"]
