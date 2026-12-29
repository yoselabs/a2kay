from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core import version
from a2kay.core.files import frontmatter_io
from a2kay.core.files.document import Document
from a2kay.core.files.frontmatter_io import FrontmatterError as DocumentError
from a2kay.core.files.frontmatter_io import dump

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def write_document(path: Path, fields: Mapping[str, object], body: str) -> str:
    doc = Document(frontmatter=dict(fields), body=body)
    path.parent.mkdir(parents=True, exist_ok=True)
    frontmatter_io.write(path, doc)
    return version.compute_version(doc)


def read_fields(path: Path) -> dict[str, object] | None:
    try:
        return dict(frontmatter_io.read(path).frontmatter)
    except (frontmatter_io.FrontmatterError, OSError, ValueError):
        return None


def read(path: Path) -> Document:
    return frontmatter_io.read(path)


def parse(text: str) -> Document:
    return frontmatter_io.parse(text)


def write(path: Path, doc: Document) -> None:
    frontmatter_io.write(path, doc)


__all__ = ["Document", "DocumentError", "dump", "parse", "read", "read_fields", "write", "write_document"]
