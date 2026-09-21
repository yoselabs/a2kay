"""Provenance index: map each K source to the entities migrated from it.

Built once per writer invocation by scanning the vault's frontmatter. It is what
lets the writer *upsert* — a manifest entry whose source is already present
resolves to the existing entity (update in place) instead of creating a duplicate.

The field is ``k_source`` (migration-runbook D10). This module read ``source_path``
until 2026-09-19, a name no vault entity has ever carried: measured against the live
vault, 229 entities were stamped ``k_source`` and 0 ``source_path``, so the index
came back empty and every already-migrated entity looked new to the writer. A second
pass would have created 229 duplicates. ``source_path`` is still accepted on read —
a reader over source accepts every spelling (AGENTS.md section 2) — but ``k_source``
is the name, and the writer stamps only that.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from lean_wire import is_empty

from a2kay.core import frontmatter_io, uri
from a2kay.services.graph_indexer import iter_indexable

if TYPE_CHECKING:
    from pathlib import Path


def build_index(vault: Path) -> dict[str, list[str]]:
    """Return ``{k_source: [entity_uri, ...]}`` for every provenance-stamped entity.

    A LIST per source, because the relation genuinely is one-to-many: six K sources
    fanned out under an earlier hand pass — a register of rows correctly became one
    ``register_item`` per row — and 44 entities sit under one. This returned a plain
    ``dict[str, str]`` until then, so it silently kept whichever entity it saw last
    and the writer resolved an upsert to an arbitrary sibling. Sorted, so a caller
    reporting the collision names the same entities every run.

    Skips ``.a2kay/`` config and ``*.distilled.md`` overlays (via ``iter_indexable``).
    Entities without a source — or without a well-formed ``type``/``id`` — are absent.
    """
    index: dict[str, list[str]] = {}
    for path in iter_indexable(vault):
        try:
            doc = frontmatter_io.read(path)
        except (frontmatter_io.FrontmatterError, OSError):
            continue
        source = doc.frontmatter.get("k_source")
        if is_empty(source):
            source = doc.frontmatter.get("source_path")  # legacy spelling, read-only
        type_ = doc.frontmatter.get("type")
        id_ = doc.frontmatter.get("id")
        if is_empty(source) or is_empty(type_) or is_empty(id_):
            continue
        try:
            entity_uri = str(uri.build(str(type_), str(id_)))
        except uri.URIError:
            continue
        index.setdefault(str(source), []).append(entity_uri)
    return {source: sorted(uris) for source, uris in index.items()}


__all__ = ["build_index"]
