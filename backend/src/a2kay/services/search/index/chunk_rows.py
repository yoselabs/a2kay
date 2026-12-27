"""The chunk rows of one vault file: what the search index stores for a note, an entity, its inline items and its attachments.

Split from :mod:`a2kay.services.search.index`. Everything here is a pure read of the vault: it makes the rows the store
writes, and never touches the database.
"""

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
    #: The entity's title, on its chunks — what a chunk's context header names it by.
    title: str | None = None
    #: The entity a chunk's entity sits in (an inline item's owner, a decision's project).
    parent: str | None = None
    #: The headings above the chunk, ``" > "``-joined.
    heading: str | None = None
    #: The section ``read(ref, section)`` opens on it.
    section: str | None = None
    #: The owning entity's effective sensitivity rank (entity-sensitivity D4).
    sens: int = 0
    #: The attachment whose text the chunk is, read with ``attachment(format="text")`` (ADR 0054).
    attachment: str | None = None
    #: The owning note's recency, epoch seconds (see :func:`note_recency`): what the embed order sorts a kind by.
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

#: Kinds that are not knowledge: an ask is a question waiting for the owner (asks).
_UNSEARCHED_KINDS = frozenset({ASK_KIND})


def note_recency(path: Path, frontmatter: Mapping[str, object], schema: EntityType | None) -> float:
    """How recent a note is, as epoch seconds: the later of its ``when`` (its kind's first dated ``time`` field, else
    ``created``) and ``updated``; the file's modified time when it carries neither, ``0`` when that cannot be read. Never later than now.

    A clone stamps every file with one checkout time, so the note's own dates come first; an a2kay write moves
    ``updated``, a hand edit of an undated note moves the file's time: either way the edit jumps the queue.
    """
    dated = [parse_timestamp(frontmatter.get(name)) for name in (schema.time_fields if schema is not None else ())]
    when = next((d for d in dated if d is not None), None) or parse_timestamp(frontmatter.get("created"))
    now = time.time()
    # Capped at now: a due or scheduled date lies ahead and must not pin its note first.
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
    """Round 5 frontmatter chunks for one already-resolved entity.

    Inline-item chunks reuse the graph indexer's own parser (``inline_items`` from
    ``graph.inline_index`` — the single parse rule, not duplicated here), so a
    search hit never joins to an item node the graph indexer itself would not make.
    Each chunk is the item's key value, typed with its inline kind, and its ``quote`` when it
    holds one (an excerpt is found by its words, its key being only the record). The identity
    chunk (title + aliases) is written for every resolved entity.
    ``line`` is the frontmatter line (1): these rows join by ``node_uri``, not line.
    """
    rows: list[Row] = []
    # An item's context is the entity that holds it.
    rows.extend(Row(item.uri, item.kind, rel, 1, _item_text(item), parent=node_uri) for item in inline_items(node_uri, schema, fm))
    title = opt_str(fm.get("title"))
    aliases = str_seq(fm.get("aliases"))
    identity_text = "\n".join([title, *aliases] if title is not None else aliases)
    if identity_text.strip():
        rows.append(Row(node_uri, type_, rel, 1, identity_text, title, parent))
    return rows


def _item_text(item: InlineItem) -> str:
    """What an inline item is searched by: its key value, then the quote it holds."""
    quote = item.values.get("quote")
    return f"{item.title}\n{quote.strip()}" if isinstance(quote, str) and quote.strip() else item.title


def _attachment_rows(path: Path, entity: Entity, rel: str, *, parent: str | None) -> list[Row]:
    """The chunks of the entity's attachment text, under the entity (ADR 0054): each binary's
    projection and each prose file (a transcript), so a deck or a conversation is found by what it says."""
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
    """(node_uri, type_, file, line, text) rows for one file, or [] if unreadable/empty.

    Body chunks first, then — for a file that resolves as an entity (Round 5) —
    frontmatter chunks: one per inline item (carrying the item's own `node_uri`)
    and a title/aliases identity chunk (the entity's own `node_uri`). Shared by
    both the full build and the incremental `update_file` path (both route
    through here), so an a2kay-written entity's items are immediately searchable
    either way.
    """
    doc = reader.document(rel)
    if doc is None:
        return []
    # Non-entity markdown is still searchable — its chunks carry no `node_uri`.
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
    # The file's own mark and its kind's default, raised by what the graph derived for
    # the entity and its container: a new child of a restricted project is restricted
    # from its first row, whichever index ran first.
    recency = note_recency(vault / rel, doc.frontmatter, schema)
    floor = max(rank(opt_str(entity.fields.get("sensitivity"))), rank(schema.sensitivity) if schema is not None else 0)
    uris = list({r.node_uri for r in rows if r.node_uri} | ({parent} if parent else set()))
    known: dict[str, int] = levels(uris) if levels is not None else {}
    level = max(floor, known.get(node_uri, 0), known.get(parent, 0) if parent else 0)
    # An inline item's row also takes its own node's level (a field declared sensitive).
    return [replace(r, sens=max(level, known.get(r.node_uri, 0) if r.node_uri else 0), recency=recency) for r in rows]
