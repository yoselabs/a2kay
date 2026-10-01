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

from collections.abc import Mapping
from typing import TYPE_CHECKING

from lean_wire import is_empty

from a2kay.services.files.walk import iter_entities

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import EntityType


def build_index(vault: Path, schemas: Mapping[str, EntityType]) -> dict[str, list[str]]:
    """Return ``{k_source: [entity_uri, ...]}`` for every provenance-stamped entity.

    A LIST per source, because the relation genuinely is one-to-many: six K sources
    fanned out under an earlier hand pass — a register of rows correctly became one
    ``register_item`` per row — and 44 entities sit under one. This returned a plain
    ``dict[str, str]`` until then, so it silently kept whichever entity it saw last
    and the writer resolved an upsert to an arbitrary sibling. Sorted, so a caller
    reporting the collision names the same entities every run.

    The entity's address is the file storage's answer for the file (ADR 0036), not its
    frontmatter ``type``/``id``: a numbered kind no longer writes ``id:``, and where an
    old file still carries one that disagrees, the folder is the identity (ADR 0032).
    Skips ``.a2kay/`` config and ``*.distilled.md`` overlays, as every walk does.
    Entities without a source are absent.
    """
    index: dict[str, list[str]] = {}
    for entity in iter_entities(vault, schemas):
        fm = entity.frontmatter
        extra = fm.get("extra")
        source = extra.get("k_source") if isinstance(extra, Mapping) else None
        if is_empty(source):
            source = fm.get("k_source")  # top-level until 2026-10-01, read-only
        if is_empty(source):
            source = fm.get("source_path")  # legacy spelling, read-only
        if is_empty(source) or entity.uri is None:
            continue
        index.setdefault(str(source), []).append(entity.uri)
    return {source: sorted(uris) for source, uris in index.items()}


__all__ = ["build_index"]
