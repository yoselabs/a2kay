from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from a2kay.core.entity import parse_timestamp
from a2kay.core.schema.coerce import opt_str, str_seq
from a2kay.core.sensitivity import rank
from a2kay.core.vault.attachments import attachments_dir
from a2kay.services.asks import ASK_KIND
from a2kay.services.graph.inline_index import InlineItem, inline_items
from a2kay.services.search.chunk import chunk_markdown
from a2kay.vaultfiles.projection import readable
from a2kay.vaultfiles.walk import entity_of

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.services.search.index.conn import LevelSource
    from a2kay.vaultfiles.walk import VaultReader


@dataclass(frozen=True)
class Row:
    """One chunk as written: whose it is, where, its text, and what its context header reads."""

    node_uri: str | None
    type_: str | None
    file: str
    line: int
    body: str
    title: str | None = None
    parent: str | None = None
    heading: str | None = None
    section: str | None = None
    sens: int = 0
    attachment: str | None = None
    recency: float = 0.0

    def values(self) -> tuple[object, ...]:
        return (
            self.node_uri,
            self.type_,
            self.file,
            self.line,
            self.body,
            self.title,
            self.parent,
            self.heading,
            self.section,
            self.sens,
            self.attachment,
            self.recency,
        )


INSERT = (
    "INSERT INTO search_chunks(node_uri, type, file, line, body, title, parent, heading, section, sens, attachment, recency) "
    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
)

_UNSEARCHED_KINDS = frozenset({ASK_KIND})


def note_recency(path: Path, frontmatter: Mapping[str, object], schema: EntityType | None) -> float:
    dated = [parse_timestamp(frontmatter.get(name)) for name in (schema.time_fields if schema is not None else ())]
    when = next((d for d in dated if d is not None), None) or parse_timestamp(frontmatter.get("created"))
    now = time.time()
    stamps = [min(d.timestamp(), now) for d in (when, parse_timestamp(frontmatter.get("updated"))) if d is not None]
    if stamps:
        return max(stamps)
    try:
        return min(path.stat().st_mtime, now)
    except OSError:
        return 0.0


def _frontmatter_chunk_rows(
    node_uri: str,
    type_: str | None,
    fm: Mapping[str, object],
    schema: EntityType | None,
    rel: str,
    *,
    parent: str | None,
) -> list[Row]:
    rows: list[Row] = []
    rows.extend(Row(item.uri, item.kind, rel, 1, _item_text(item), parent=node_uri) for item in inline_items(node_uri, schema, fm))
    title = opt_str(fm.get("title"))
    aliases = str_seq(fm.get("aliases"))
    identity_text = "\n".join([title, *aliases] if title is not None else aliases)
    if identity_text.strip():
        rows.append(Row(node_uri, type_, rel, 1, identity_text, title, parent))
    return rows


def _item_text(item: InlineItem) -> str:
    quote = item.values.get("quote")
    return f"{item.title}\n{quote.strip()}" if isinstance(quote, str) and quote.strip() else item.title


def _attachment_rows(path: Path, entity: Entity, rel: str, *, parent: str | None) -> list[Row]:
    if entity.meta is None or not entity.meta.attachments:
        return []
    folder = attachments_dir(path)
    node_uri = str(entity.ref)
    rows: list[Row] = []
    for entry in entity.meta.attachments:
        text = readable(folder, entry)
        if text is None:
            continue
        rows.extend(
            Row(node_uri, entity.type, rel, c.line, c.text, entity.title, parent, heading_path(c.headings), None, attachment=entry.name)
            for c in chunk_markdown(text)
        )
    return rows


def heading_path(headings: Sequence[str]) -> str | None:
    return " > ".join(headings) if headings else None


def rows_of_file(vault: Path, rel: str, schemas: dict[str, EntityType], reader: VaultReader, levels: LevelSource | None) -> list[Row]:
    doc = reader.document(rel)
    if doc is None:
        return []
    entity = entity_of(vault, rel, doc, schemas, reader.containers, read=reader.document)
    if entity is None:
        recency = note_recency(vault / rel, doc.frontmatter, None)
        return [
            Row(None, None, rel, c.line, c.text, heading=heading_path(c.headings), section=c.section, recency=recency)
            for c in chunk_markdown(doc.body)
        ]
    if entity.type in _UNSEARCHED_KINDS:
        return []
    node_uri = str(entity.ref)
    title = entity.title
    parent = str(entity.parent) if entity.parent is not None else None
    rows = [
        Row(node_uri, entity.type, rel, c.line, c.text, title, parent, heading_path(c.headings), c.section)
        for c in chunk_markdown(entity.body)
    ]
    rows.extend(_frontmatter_chunk_rows(node_uri, entity.type, entity.fields, schemas.get(entity.type), rel, parent=parent))
    rows.extend(_attachment_rows(vault / rel, entity, rel, parent=parent))
    schema = schemas.get(entity.type)
    recency = note_recency(vault / rel, doc.frontmatter, schema)
    floor = max(rank(opt_str(entity.fields.get("sensitivity"))), rank(schema.sensitivity) if schema is not None else 0)
    uris = list({r.node_uri for r in rows if r.node_uri} | ({parent} if parent else set()))
    known: dict[str, int] = levels(uris) if levels is not None else {}
    level = max(floor, known.get(node_uri, 0), known.get(parent, 0) if parent else 0)
    return [replace(r, sens=max(level, known.get(r.node_uri, 0) if r.node_uri else 0), recency=recency) for r in rows]
