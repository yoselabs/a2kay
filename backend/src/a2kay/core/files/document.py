"""A markdown document as a2kay holds it: YAML frontmatter plus a body.

The value every layer passes around — the shelf's ``any_frontmatter.Document``. Re-exported
apart from :mod:`a2kay.core.files.frontmatter_io` so the entity model can name a document without
importing file I/O ("core model never imports core I/O" is an import contract).
"""

from __future__ import annotations

from any_frontmatter import Document

__all__ = ["Document"]
