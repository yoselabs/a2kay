"""A markdown body as addressable sections, and the budgeted view a read returns.

A read used to have one unit, the whole body, so a 90K-char project came back whole.
This module gives it a smaller one (05-read-granularity §4.1):

- a **section** is an ATX heading plus its subtree, up to the next heading of the same or
  a higher level; its id is the heading's GitHub-style slug, deduped ``-2``, ``-3`` in
  document order, so it survives inserting a section elsewhere;
- a **line part** (``lines:A-B``, 1-based, inclusive, counted in the whole body) is the
  fallback for text with no headings to cut at — call transcripts, dumps;
- :func:`budgeted` is the rule: a body within the budget comes back whole; over it, the
  lead plus an outline the caller picks a section from.

Pure: no I/O, nothing about entities. Lines inside a fenced code block are not headings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

#: A read's body budget in characters (05 §4.1): Claude Code's tool-output limit is in
#: tokens (25K by default) and Cyrillic runs ~2.5-3 chars a token, so 24K chars is
#: 8-10K tokens at worst and leaves room for the fields and links around the body.
READ_BODY_CHARS = 24_000
#: The most rows an outline carries; past it the deepest level folds into its parent.
OUTLINE_MAX = 200
#: An ``id`` that asks for the whole body, whatever its size.
ALL = "*"

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^[ \t]{0,3}(```|~~~)")
_LINES_ID = re.compile(r"^lines:(\d+)-(\d+)$")


@dataclass(frozen=True)
class Section:
    """One addressable part of a body: a heading's subtree, or a line range."""

    id: str
    heading: str
    level: int
    chars: int
    start: int  # offset into the text it was cut from
    end: int


@dataclass(frozen=True)
class View:
    """What a budgeted read shows: a body, and the outline when that body is not all of it."""

    body: str
    outline: list[Section] | None
    truncated: bool


def slug(text: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces to hyphens."""
    out = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
    return out or "section"


def outline(body: str) -> list[Section]:
    """Every heading section of ``body``, in document order, ids deduped."""
    heads: list[tuple[int, int, str]] = []  # (offset, level, heading)
    offset = 0
    fenced = False
    for line in body.splitlines(keepends=True):
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and (m := _HEADING.match(line.rstrip("\r\n"))):
            heads.append((offset, len(m.group(1)), m.group(2)))
        offset += len(line)
    used: set[str] = set()
    rows: list[Section] = []
    for i, (start, level, heading) in enumerate(heads):
        end = next((s for s, lvl, _ in heads[i + 1 :] if lvl <= level), len(body))
        base = candidate = slug(heading)
        n = 1
        while candidate in used:
            n += 1
            candidate = f"{base}-{n}"
        used.add(candidate)
        rows.append(Section(id=candidate, heading=heading, level=level, chars=end - start, start=start, end=end))
    return rows


def lead(body: str) -> str:
    """The text before the first heading (all of it when there is none)."""
    rows = outline(body)
    return body[: rows[0].start] if rows else body


def section(body: str, id_: str) -> str | None:
    """The text of section ``id_`` (a heading slug or ``lines:A-B``), or ``None`` if there is none."""
    found = locate(body, id_)
    return found[0] if found is not None else None


def locate(body: str, id_: str) -> tuple[str, int] | None:
    """Section ``id_``'s text and the body line it starts on, or ``None`` if there is none."""
    span = _span(body, id_)
    if span is None:
        return None
    start, end = span
    return body[start:end], body[:start].count("\n") + 1


def budgeted_section(body: str, id_: str, *, budget: int = READ_BODY_CHARS) -> View | None:
    """Section ``id_`` of ``body`` through :func:`budgeted`, or ``None`` if there is none.

    Every id in the view's outline is the one the whole body gives that part, so it can
    go straight back as ``id_``: a line part counts lines of the body, and a heading keeps
    its body-wide dedupe (the second ``### Notes`` is ``notes-2`` even when it is the
    first under the section read).
    """
    span = _span(body, id_)
    if span is None:
        return None
    start, end = span
    view = budgeted(body[start:end], budget=budget, base_line=body[:start].count("\n") + 1)
    if view.outline is None:
        return view
    body_ids = {row.start: row.id for row in outline(body)}
    rows = [replace(row, id=body_ids.get(start + row.start, row.id)) if row.level else row for row in view.outline]
    return View(body=view.body, outline=rows, truncated=view.truncated)


def _span(body: str, id_: str) -> tuple[int, int] | None:
    """Where section ``id_`` sits in ``body``, as offsets."""
    if id_.startswith("lines:"):
        return _lines(body, id_)
    for row in outline(body):
        if row.id == id_:
            return row.start, row.end
    return None


def hint(body: str, *, budget: int = READ_BODY_CHARS, limit: int = 20) -> list[str]:
    """The first ``limit`` ids a caller can ask for: headings, else line parts."""
    rows = outline(body) or line_parts(body, budget)
    return [r.id for r in rows[:limit]]


def line_parts(text: str, budget: int, *, base_line: int = 1) -> list[Section]:
    """``text`` cut into line ranges of at most ``budget`` chars, at blank lines where it can.

    A single line longer than the budget is a part of its own (and over budget). Ids count
    lines from ``base_line``, so a part of a section names lines of the whole body.
    """
    lines = text.splitlines(keepends=True)
    parts: list[Section] = []
    first, size, offset = 0, 0, 0  # index of the part's first line, its chars, its offset
    last_blank: int | None = None  # index just past the part's last blank line
    for i, line in enumerate(lines):
        while size and size + len(line) > budget:
            cut = last_blank if last_blank is not None and first < last_blank <= i else i
            parts.append(_part(lines, first, cut, offset, base_line))
            offset += sum(len(x) for x in lines[first:cut])
            first, size, last_blank = cut, sum(len(x) for x in lines[cut:i]), None
        size += len(line)
        if not line.strip():
            last_blank = i + 1
    if first < len(lines):
        parts.append(_part(lines, first, len(lines), offset, base_line))
    return parts


def budgeted(body: str, *, budget: int = READ_BODY_CHARS, base_line: int = 1) -> View:
    """``body`` whole when it fits ``budget``; otherwise its lead and an outline.

    The lead is the text before the first heading. When there is none and one heading
    spans the whole text (a body that opens with its ``# title``, or a section read on
    its own), the view descends into it: its heading line is the lead and its subtree
    the outline. Text with no heading to cut at — or a lead too long itself — is
    outlined as line parts, and the body is the first of them.
    """
    if len(body) <= budget:
        return View(body=body, outline=None, truncated=False)
    rows = outline(body)
    if rows and not body[: rows[0].start].strip():
        top = min(r.level for r in rows)
        tops = [r for r in rows if r.level == top]
        if len(tops) == 1 and tops[0].end == len(body):
            rows = rows[1:]  # the one container is the view itself
            if rows:
                return _lead_and_outline(body, 0, rows[0].start, rows, budget, base_line)
    if not rows:
        parts = line_parts(body, budget, base_line=base_line)
        return View(body=body[parts[0].start : parts[0].end], outline=parts, truncated=True)
    if body[: rows[0].start].strip():
        return _lead_and_outline(body, 0, rows[0].start, rows, budget, base_line)
    return _lead_and_outline(body, rows[0].start, rows[0].end, rows, budget, base_line)


def _lead_and_outline(body: str, start: int, end: int, rows: list[Section], budget: int, base_line: int) -> View:
    """``body[start:end]`` as the shown text, the rows as its outline; line parts when the text is over budget."""
    rows = _fold(rows)
    head = body[start:end]
    if len(head) <= budget:
        return View(body=head, outline=rows, truncated=True)
    parts = line_parts(head, budget, base_line=base_line + body[:start].count("\n"))
    return View(body=head[parts[0].start : parts[0].end], outline=[*parts, *rows], truncated=True)


def _fold(rows: list[Section]) -> list[Section]:
    """Drop the deepest level until the outline fits; a parent's ``chars`` already counts its subtree."""
    while len(rows) > OUTLINE_MAX and len({r.level for r in rows}) > 1:
        deepest = max(r.level for r in rows)
        rows = [r for r in rows if r.level != deepest]
    return rows[:OUTLINE_MAX]


def _part(lines: list[str], first: int, stop: int, offset: int, base_line: int) -> Section:
    chars = sum(len(x) for x in lines[first:stop])
    ident = f"lines:{base_line + first}-{base_line + stop - 1}"
    return Section(id=ident, heading=ident, level=0, chars=chars, start=offset, end=offset + chars)


def _lines(body: str, id_: str) -> tuple[int, int] | None:
    m = _LINES_ID.match(id_)
    if m is None:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    lines = body.splitlines(keepends=True)
    if not 1 <= a <= b <= len(lines):
        return None
    start = sum(len(x) for x in lines[: a - 1])
    return start, start + sum(len(x) for x in lines[a - 1 : b])


__all__ = [
    "ALL",
    "OUTLINE_MAX",
    "READ_BODY_CHARS",
    "Section",
    "View",
    "budgeted",
    "budgeted_section",
    "hint",
    "lead",
    "line_parts",
    "locate",
    "outline",
    "section",
    "slug",
]
