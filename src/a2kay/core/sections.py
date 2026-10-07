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

Pure: no I/O, nothing about entities. Lines inside a fenced code block are not headings.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace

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

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^[ \t]{0,3}(```|~~~)")
#: ``lines:A-B``, or ``lines:N:A-B`` — characters ``A`` to ``B`` (0-based, ``B`` excluded) of line ``N``.
_LINES_ID = re.compile(r"^lines:(\d+)(?:-(\d+)|:(\d+)-(\d+))$")
_BREAK = re.compile(r"^ {0,3}([-*_])( *\1){2,} *$")
_COMMENT = re.compile(r"^\s*<!--.*-->\s*$")
#: A stray YAML block (``---`` / ``key: value`` lines / ``---``) left at the top of a body.
_YAML_BLOCK = re.compile(r"\A---[ \t]*\n(?:(?:[\w-]+:.*|[ \t-].*)\n)+---[ \t]*\n?\Z")
#: An outline row's JSON without its values: ``{"id":"","heading":"","level":,"chars":},``.
_ROW_FRAME = 41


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


def wire_len(text: str) -> int:
    """The bytes ``text`` takes inside a JSON string on the wire: UTF-8, escapes included."""
    return len(json.dumps(text, ensure_ascii=False).encode()) - 2


def row_bytes(row: Section) -> int:
    """What one outline row costs on the wire, as ``{id, heading, level, chars}``."""
    return _ROW_FRAME + wire_len(row.id) + wire_len(row.heading) + len(str(row.level)) + len(str(row.chars))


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


def lead(body: str, *, budget: int = LEAD_BYTES) -> str:
    """The opening of ``body`` a cut read shows: never a separator, never a bare title.

    Blank lines, thematic breaks and HTML comments at the top are skipped. Then paragraphs
    are taken in order: up to a heading once a prose paragraph is in hand (the author's own
    lead), and never past ``budget``; a first prose paragraph over the budget is cut at a
    line, else a word. Empty only for a body with no text.
    """
    start, end = _lead_span(body, budget)
    return body[start:end]


def _lead_span(body: str, budget: int) -> tuple[int, int]:
    """Where :func:`lead` sits in ``body``, as offsets."""
    blocks = _blocks(body)
    while blocks and (not _meaningful(text := body[blocks[0][0] : blocks[0][1]]) or _YAML_BLOCK.match(text)):
        blocks.pop(0)
    if not blocks or budget <= 0:
        return 0, 0
    start, end, prose = blocks[0][0], blocks[0][0], False
    for b_start, b_end in blocks:
        text = body[b_start:b_end]
        if prose and _is_heading_block(text):
            break
        if wire_len(body[start:b_end]) > budget:
            if not prose:
                end = start + len(_cut(body[start:b_end], budget))
            break
        end = b_end
        prose = prose or _has_prose(text)
    return start, end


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


def budgeted_section(body: str, id_: str, *, budget: int = READ_BYTES, room: int | None = None, part: int = PART_BYTES) -> View | None:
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
    view = budgeted(body[start:end], budget=budget, room=room, part=part, base_line=body[:start].count("\n") + 1)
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


def hint(body: str, *, part: int = PART_BYTES, limit: int = 20) -> list[str]:
    """The first ``limit`` ids a caller can ask for: headings, else line parts."""
    rows = outline(body) or line_parts(body, part)
    return [r.id for r in rows[:limit]]


def line_parts(text: str, budget: int, *, base_line: int = 1) -> list[Section]:
    """``text`` cut into line ranges of at most ``budget`` wire bytes, at blank lines where it can.

    A single line longer than the budget is cut at word breaks into parts of its own
    characters. Ids count lines from ``base_line``, so a part of a section names lines of
    the whole body.
    """
    lines = text.splitlines(keepends=True)
    sizes = [wire_len(x) for x in lines]
    parts: list[Section] = []
    first, size, offset = 0, 0, 0  # index of the part's first line, its bytes, its offset
    last_blank: int | None = None  # index just past the part's last blank line
    for i, line in enumerate(lines):
        if sizes[i] > budget:
            if first < i:
                parts.append(_part(lines, first, i, offset, base_line))
                offset += sum(len(x) for x in lines[first:i])
            parts += _line_pieces(line, budget, base_line + i, offset)
            offset += len(line)
            first, size, last_blank = i + 1, 0, None
            continue
        while size and size + sizes[i] > budget:
            cut = last_blank if last_blank is not None and first < last_blank <= i else i
            parts.append(_part(lines, first, cut, offset, base_line))
            offset += sum(len(x) for x in lines[first:cut])
            first, size, last_blank = cut, sum(sizes[cut:i]), None
        size += sizes[i]
        if not line.strip():
            last_blank = i + 1
    if first < len(lines):
        parts.append(_part(lines, first, len(lines), offset, base_line))
    return parts


def budgeted(body: str, *, budget: int = READ_BYTES, room: int | None = None, part: int = PART_BYTES, base_line: int = 1) -> View:
    """``body`` whole when it fits ``budget``; otherwise as much of its opening as fits, and an outline.

    The opening is the :func:`lead` extended by whole sections (a body with headings) or whole
    lines (one without) while it and the outline of the rest stay within ``room``
    (reads-fill-the-budget: a cut read used to stop at its lead, a median 508 bytes of a
    12,000-byte budget, so the agent paid a second call for what the first had room for).
    When nothing past the lead fits, the view is the lead and the outline below.

    The outline is every heading section; a body that is one heading over everything (it
    opens with its ``# title``, or it is a section read on its own) is outlined by what is
    under that heading. Text before the first heading that the lead does not show is listed
    as line parts first, so it stays reachable. Lead and outline are kept within ``room``
    (default ``budget``): the deepest level folds into its parent while they do not fit, and
    a single level that still does not becomes line parts of ``part`` bytes. Text with no
    heading at all is outlined as line parts.
    """
    if wire_len(body) <= budget:
        return View(body=body, outline=None, truncated=False)
    room = budget if room is None else room
    lead_start, lead_end = _lead_span(body, min(LEAD_BYTES, room))  # fields are never cut: the lead gives way
    shown = body[lead_start:lead_end]
    rows = outline(body)
    if rows and not body[: rows[0].start].strip():
        top = min(r.level for r in rows)
        tops = [r for r in rows if r.level == top]
        if len(tops) == 1 and tops[0].end == len(body):
            rows = rows[1:]  # the one container is the view itself
    filled = _filled(body, lead_start, lead_end, rows, room, part, base_line)
    if filled is not None:
        return filled
    if not rows:
        return View(body=shown, outline=line_parts(body, part, base_line=base_line), truncated=True)
    head: list[Section] = []
    preamble = body[: rows[0].start]
    if body[lead_end : rows[0].start].strip() and _meaningful(preamble):
        head = line_parts(preamble, part, base_line=base_line)
    return View(body=shown, outline=_fit(body, head, rows, room - wire_len(shown), part, base_line), truncated=True)


def _filled(body: str, lead_start: int, lead_end: int, rows: list[Section], room: int, part: int, base_line: int) -> View | None:
    """The opening past the lead that fits ``room`` with the outline of the rest, or ``None``.

    With headings, the opening ends where a section starts: the last start whose opening plus
    the rows from there on fit. Without, it ends at a line, and the rest is line parts. Text the
    lead skipped at the top (a stray YAML block) stays reachable as line parts in front."""
    skipped = body[:lead_start]
    head: list[Section] = line_parts(skipped, part, base_line=base_line) if _meaningful(skipped) else []
    room -= sum(row_bytes(r) for r in head)
    if rows:
        tail = [0] * (len(rows) + 1)  # tail[i]: what rows[i:] cost as outline rows
        for i in range(len(rows) - 1, -1, -1):
            tail[i] = tail[i + 1] + row_bytes(rows[i])
        best: int | None = None
        size, at = 0, lead_start
        for i, row in enumerate(rows):
            size += wire_len(body[at : row.start])  # escapes are per character, so sizes add
            at = row.start
            if row.start > lead_end and size + tail[i] <= room:
                best = i
        if best is None:
            return None
        cut = rows[best].start
        grown = _into_section(body, lead_start, cut, rows, best, room - tail[best + 1], part, base_line)
        if grown is not None:
            end, parts = grown
            return View(body=body[lead_start:end], outline=[*head, *parts, *rows[best + 1 :]], truncated=True)
        return View(body=body[lead_start:cut], outline=[*head, *rows[best:]], truncated=True)
    rest_cost = sum(row_bytes(r) for r in line_parts(body[lead_end:], part))
    end = lead_start + len(_whole_lines(body[lead_start:], room - rest_cost))
    if end <= lead_end:
        return None
    rest = line_parts(body[end:], part, base_line=base_line + body[:end].count("\n"))
    shown = body[lead_start:end]
    if wire_len(shown) + sum(row_bytes(r) for r in rest) > room:
        return None
    return View(body=shown, outline=[*head, *rest], truncated=True)


def _into_section(
    body: str, lead_start: int, cut: int, rows: list[Section], i: int, room: int, part: int, base_line: int
) -> tuple[int, list[Section]] | None:
    """Grow an opening that stops at ``rows[i]`` into that section's own text, by whole lines.

    Only up to its first sub-heading: past it the rows take over. A call is often one
    ``## Transcript`` over everything, and whole sections alone left most of the room empty.
    Returns where the opening now ends and the line parts of the section text it leaves."""
    stop = rows[i + 1].start if i + 1 < len(rows) else rows[i].end
    own = body[cut:stop]
    opening = wire_len(body[lead_start:cut])
    taken = _whole_lines(own, room - opening - sum(row_bytes(r) for r in line_parts(own, part)))
    if not taken.strip() or (_HEADING.match(taken.strip()) and "\n" not in taken.strip()):
        return None  # nothing past the heading line fits
    end = cut + len(taken)
    parts = line_parts(body[end:stop], part, base_line=base_line + body[:end].count("\n")) if end < stop else []
    if opening + wire_len(taken) + sum(row_bytes(r) for r in parts) > room:
        return None
    return end, parts


def _whole_lines(text: str, budget: int) -> str:
    """The longest run of whole lines opening ``text`` within ``budget`` bytes."""
    taken, size = 0, 0
    for line in text.splitlines(keepends=True):
        size += wire_len(line)
        if size > budget:
            break
        taken += len(line)
    return text[:taken]


def _fit(body: str, head: list[Section], rows: list[Section], room: int, part: int, base_line: int) -> list[Section]:
    """``head`` + ``rows`` within ``room`` bytes: fold the deepest level, then fall back to line parts."""

    def cost(rs: list[Section]) -> int:
        return sum(row_bytes(r) for r in [*head, *rs])

    while cost(rows) > room and len({r.level for r in rows}) > 1:
        deepest = max(r.level for r in rows)
        rows = [r for r in rows if r.level != deepest]
    if cost(rows) <= room:
        return [*head, *rows]
    return line_parts(body, part, base_line=base_line)


def _blocks(text: str) -> list[tuple[int, int]]:
    """``text``'s paragraphs as offsets: runs of non-blank lines, each ending past its last newline."""
    out: list[tuple[int, int]] = []
    start: int | None = None
    offset = 0
    for line in text.splitlines(keepends=True):
        if line.strip():
            if start is None:
                start = offset
        elif start is not None:
            out.append((start, offset))
            start = None
        offset += len(line)
    if start is not None:
        out.append((start, offset))
    return out


def _filler(line: str) -> bool:
    """A line that says nothing on its own: blank, a thematic break, an HTML comment."""
    return not line.strip() or bool(_BREAK.match(line)) or bool(_COMMENT.match(line))


def _meaningful(text: str) -> bool:
    return any(not _filler(line) for line in text.splitlines())


def _has_prose(text: str) -> bool:
    return any(not _filler(line) and not _HEADING.match(line) for line in text.splitlines())


def _is_heading_block(text: str) -> bool:
    return bool(_HEADING.match(text.splitlines()[0])) if text else False


def _cut(text: str, budget: int) -> str:
    """The longest opening of ``text`` within ``budget`` bytes, cut after a line, else after a word."""
    taken = ""
    for line in text.splitlines(keepends=True):
        if wire_len(taken + line) > budget:
            break
        taken += line
    if taken:
        return taken
    words = re.split(r"(?<=\s)", text)
    for word in words:
        if wire_len(taken + word) > budget:
            break
        taken += word
    return taken or text[: max(budget // 4, 1)]


def _part(lines: list[str], first: int, stop: int, offset: int, base_line: int) -> Section:
    chars = sum(len(x) for x in lines[first:stop])
    ident = f"lines:{base_line + first}-{base_line + stop - 1}"
    return Section(id=ident, heading=ident, level=0, chars=chars, start=offset, end=offset + chars)


def _line_pieces(line: str, budget: int, n: int, offset: int) -> list[Section]:
    """``line`` (line ``n``, at ``offset``) cut at word breaks into parts of at most ``budget`` bytes."""
    out: list[Section] = []
    start, at, size = 0, 0, 0
    for word in re.split(r"(?<=\s)", line):
        rest, cost = word, wire_len(word)
        if size and size + cost > budget:
            out.append(_piece(n, start, at, offset))
            start, size = at, 0
        while cost > budget:  # one word longer than a part: cut it where the budget ends
            head = len(_cut(rest, budget))
            out.append(_piece(n, at, at + head, offset))
            at, rest = at + head, rest[head:]
            start, cost = at, wire_len(rest)
        at += len(rest)
        size += cost
    if start < len(line):
        out.append(_piece(n, start, len(line), offset))
    return out


def _piece(n: int, a: int, b: int, offset: int) -> Section:
    ident = f"lines:{n}:{a}-{b}"
    return Section(id=ident, heading=ident, level=0, chars=b - a, start=offset + a, end=offset + b)


def _lines(body: str, id_: str) -> tuple[int, int] | None:
    m = _LINES_ID.match(id_)
    if m is None:
        return None
    lines = body.splitlines(keepends=True)
    if m.group(3) is not None:  # characters of one line
        n, a, b = int(m.group(1)), int(m.group(3)), int(m.group(4))
        if not (1 <= n <= len(lines) and 0 <= a < b <= len(lines[n - 1])):
            return None
        start = sum(len(x) for x in lines[: n - 1])
        return start + a, start + b
    a, b = int(m.group(1)), int(m.group(2))
    if not 1 <= a <= b <= len(lines):
        return None
    start = sum(len(x) for x in lines[: a - 1])
    return start, start + sum(len(x) for x in lines[a - 1 : b])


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
