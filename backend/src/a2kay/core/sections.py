"""A markdown body as addressable sections, and the budgeted view a read returns.

A read used to have one unit, the whole body, so a 90K-char project came back whole.
This module gives it a smaller one (05-read-granularity §4.1, read-fits-a-client):

- a **section** is an ATX heading plus its subtree, up to the next heading of the same or
  a higher level; its id is the heading's GitHub-style slug, deduped ``-2``, ``-3`` in
  document order, so it survives inserting a section elsewhere;
- a **line part** (``lines:A-B``, 1-based, inclusive, counted in the whole body) is the
  fallback for text with no headings to cut at — call transcripts, dumps, one big table;
  a line too long for one part (a raw machine transcript is one 60K-char line) is cut at
  word breaks into ``lines:N:A-B``, characters ``A`` to ``B`` of line ``N`` (long-line-parts);
- :func:`budgeted` is the rule: a body within the budget comes back whole; over it, the
  lead plus an outline the caller picks a section from, the outline itself kept in its room.

Every budget here is in **wire bytes** (:func:`wire_len`): what the text costs inside the
JSON string a client receives, UTF-8, escapes included. ``Section.chars`` stays characters:
it is a size hint for the reader, not a budget.

The split and the fitting — heading sections, slug ids, ``lines:`` parts, the lead, the
filled opening and the outline that folds to fit — are any-markdown's (``Markdown``,
``Budget``); this module is a2kay's read policy over them: the sizes, measured in wire bytes.

Pure: no I/O, nothing about entities. Lines inside a fenced code block are not headings.
"""

from __future__ import annotations

import json

from any_markdown import Budget, Markdown, Section, View, slug

#: A whole read response's budget, in UTF-8 bytes of the JSON a client receives
#: (read-fits-a-client D2): 2.4K-4K tokens, about twice an average call in the cold-agent
#: reviews and a third of Claude Code's ~10K-token warning.
READ_BYTES = 12_000
#: The most a lead takes (D4): ~350 English tokens, enough to say what a document is.
LEAD_BYTES = 1_500
#: What a section read's own header (ref, title, version, section id) may take.
SECTION_HEADER_BYTES = 1_000
#: The size of a line part: small enough to come back whole in a section read.
PART_BYTES = READ_BYTES - SECTION_HEADER_BYTES
#: An ``id`` that asks for the whole body, whatever its size.
ALL = "*"

#: An outline row's JSON without its values: ``{"id":"","heading":"","level":,"chars":},``.
_ROW_FRAME = 41


def wire_len(text: str) -> int:
    """The bytes ``text`` takes inside a JSON string on the wire: UTF-8, escapes included."""
    return len(json.dumps(text, ensure_ascii=False).encode()) - 2


def row_bytes(row: Section) -> int:
    """What one outline row costs on the wire, as ``{id, heading, level, chars}``."""
    return _ROW_FRAME + wire_len(row.id) + wire_len(row.heading) + len(str(row.level)) + len(str(row.chars))


#: a2kay's read sizes: wire bytes, its outline row, its lead.
_WIRE = Budget(lead=LEAD_BYTES, measure=wire_len, row_cost=row_bytes)


def outline(body: str) -> list[Section]:
    """Every heading section of ``body``, in document order, ids deduped."""
    return list(Markdown(body).sections)


def lead(body: str, *, budget: int = LEAD_BYTES) -> str:
    """The opening of ``body`` a cut read shows: never a separator, never a bare title."""
    return _WIRE.lead_of(body, budget)


def section(body: str, id_: str) -> str | None:
    """The text of section ``id_`` (a heading slug or ``lines:A-B``), or ``None`` if there is none."""
    found = locate(body, id_)
    return found[0] if found is not None else None


def locate(body: str, id_: str) -> tuple[str, int] | None:
    """Section ``id_``'s text and the body line it starts on, or ``None`` if there is none."""
    found = Markdown(body).section(id_)
    if found is None:
        return None
    return body[found.start : found.end], body[: found.start].count("\n") + 1


def budgeted_section(body: str, id_: str, *, budget: int = READ_BYTES, room: int | None = None, part: int = PART_BYTES) -> View | None:
    """Section ``id_`` of ``body`` through :func:`budgeted`, or ``None`` if there is none; outline
    ids are the whole body's, so each goes straight back as ``id_``."""
    return _WIRE.section_view(body, id_, budget, room=room, part=part)


def hint(body: str, *, part: int = PART_BYTES, limit: int = 20) -> list[str]:
    """The first ``limit`` ids a caller can ask for: headings, else line parts."""
    return _WIRE.hint(body, part=part, limit=limit)


def line_parts(text: str, budget: int, *, base_line: int = 1) -> list[Section]:
    """``text`` cut into line ranges of at most ``budget`` wire bytes, at blank lines where it can."""
    return _WIRE.line_parts(text, budget, base_line=base_line)


def budgeted(body: str, *, budget: int = READ_BYTES, room: int | None = None, part: int = PART_BYTES, base_line: int = 1) -> View:
    """``body`` whole when it fits ``budget``; otherwise as much of its opening as fits, and an
    outline of the rest, within ``room`` (default ``budget``) — any-markdown's ``Budget.view``
    in wire bytes (reads-fill-the-budget)."""
    return _WIRE.view(body, budget, room=room, part=part, base_line=base_line)


__all__ = [
    "ALL",
    "LEAD_BYTES",
    "PART_BYTES",
    "READ_BYTES",
    "SECTION_HEADER_BYTES",
    "Section",
    "View",
    "budgeted",
    "budgeted_section",
    "hint",
    "lead",
    "line_parts",
    "locate",
    "outline",
    "row_bytes",
    "section",
    "slug",
    "wire_len",
]
