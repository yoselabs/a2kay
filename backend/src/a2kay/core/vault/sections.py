from __future__ import annotations

import json

from any_markdown import Budget, Markdown, Section, View, slug

READ_BYTES = 12_000
LEAD_BYTES = 1_500
SECTION_HEADER_BYTES = 1_000
PART_BYTES = READ_BYTES - SECTION_HEADER_BYTES
ALL = "*"

_ROW_FRAME = 41


def wire_len(text: str) -> int:
    return len(json.dumps(text, ensure_ascii=False).encode()) - 2


def row_bytes(row: Section) -> int:
    return _ROW_FRAME + wire_len(row.id) + wire_len(row.heading) + len(str(row.level)) + len(str(row.chars))


_WIRE = Budget(lead=LEAD_BYTES, measure=wire_len, row_cost=row_bytes)


def outline(body: str) -> list[Section]:
    return list(Markdown(body).sections)


def lead(body: str, *, budget: int = LEAD_BYTES) -> str:
    return _WIRE.lead_of(body, budget)


def section(body: str, id_: str) -> str | None:
    found = locate(body, id_)
    return found[0] if found is not None else None


def locate(body: str, id_: str) -> tuple[str, int] | None:
    found = Markdown(body).section(id_)
    if found is None:
        return None
    return body[found.start : found.end], body[: found.start].count("\n") + 1


def budgeted_section(body: str, id_: str, *, budget: int = READ_BYTES, room: int | None = None, part: int = PART_BYTES) -> View | None:
    return _WIRE.section_view(body, id_, budget, room=room, part=part)


def hint(body: str, *, part: int = PART_BYTES, limit: int = 20) -> list[str]:
    return _WIRE.hint(body, part=part, limit=limit)


def line_parts(text: str, budget: int, *, base_line: int = 1) -> list[Section]:
    return _WIRE.line_parts(text, budget, base_line=base_line)


def budgeted(body: str, *, budget: int = READ_BYTES, room: int | None = None, part: int = PART_BYTES, base_line: int = 1) -> View:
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
