"""A markdown document as a2kay holds it: YAML frontmatter plus a body.

The value every layer passes around. It lives apart from :mod:`a2kay.core.frontmatter_io`,
which reads and writes it, so the entity model can name a document without importing file
I/O — "core model never imports core I/O" is an import contract (architecture review 6).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from yaml_merge import merge_into

if TYPE_CHECKING:
    from collections.abc import Mapping


@dataclass
class Document:
    # Frontmatter is arbitrary user YAML — the dict[str, Any] looseness is the
    # contract (the no-dict-str-any lint is disabled for this reason).
    frontmatter: dict[str, Any]
    body: str

    def with_frontmatter(self, frontmatter: Mapping[str, Any], *, body: str | None = None) -> Document:
        """This document with its frontmatter replaced, keeping its comments.

        ``frontmatter`` is the COMPLETE new mapping, never a patch: a key it omits
        is removed. ``self.frontmatter`` donates the comments and nothing else, so
        the right argument is the ``{**doc.frontmatter, "k": v}`` payload a caller
        already builds, and ``{"k": v}`` would truncate the document.

        Every write path goes through this instead of constructing ``Document``
        from the payload directly. A plain dict does not carry ruamel's comment
        attachments, so spreading the parsed map into one dropped the leading
        document comment and every per-key trailing comment — the loss ``parse``
        returns a ``CommentedMap`` un-copied to avoid, defeated one step later.
        """
        merged = cast("dict[str, Any]", merge_into(self.frontmatter, frontmatter))
        return Document(frontmatter=merged, body=self.body if body is None else body)


__all__ = ["Document"]
