"""Provenance index: map each migrated entity's ``source_path`` to its entity uri.

Built once per writer invocation by scanning the vault's frontmatter. It is what
lets the writer *upsert* — a manifest entry whose ``source_path`` is already present
resolves to the existing entity (update in place) instead of creating a duplicate.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from lean_wire import is_empty

from a2kay.core import frontmatter_io, uri
from a2kay.services.graph_indexer import iter_indexable

if TYPE_CHECKING:
    from pathlib import Path


def build_index(vault: Path) -> dict[str, str]:
    """Return ``{source_path: entity_uri}`` for every provenance-stamped entity.

    Skips ``.a2kay/`` config and ``*.distilled.md`` overlays (via ``iter_indexable``).
    Entities without a ``source_path`` — or without a well-formed ``type``/``id`` —
    are absent.
    """
    index: dict[str, str] = {}
    for path in iter_indexable(vault):
        try:
            doc = frontmatter_io.read(path)
        except (frontmatter_io.FrontmatterError, OSError):
            continue
        source_path = doc.frontmatter.get("source_path")
        type_ = doc.frontmatter.get("type")
        id_ = doc.frontmatter.get("id")
        if is_empty(source_path) or is_empty(type_) or is_empty(id_):
            continue
        try:
            entity_uri = str(uri.build(str(type_), str(id_)))
        except uri.URIError:
            continue
        index[str(source_path)] = entity_uri
    return index


__all__ = ["build_index"]
