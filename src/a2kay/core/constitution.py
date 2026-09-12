"""Parse the ingestion constitution (`.a2kay/constitution.md`).

The constitution is cross-cutting ingestion *judgment* rules — the advisory layer
above validation (which is mechanical/blocking) and per-type ``when_to_use`` guidance.
It is prose with just-enough structure: each top-level ``##`` heading names a **scope**
— the literal ``global`` (rules that bind every entity) or a field name (e.g.
``statements``, ``strength``). Heading-matching lets a rule be delivered to exactly the
ingest it governs (``ontology.describe`` returns ``global`` + the sections whose heading
matches a field the type declares), while the file stays plain markdown a human authors
and git versions.

Stateless: re-read per call (the file is small, edits rare); nothing is persisted or
derived. Headings other than ``global`` are matched verbatim by consumers — the parser
does NOT validate that a heading corresponds to a real field.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

GLOBAL_SCOPE = "global"

_HEADING = re.compile(r"^##\s+(.+?)\s*$")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def _is_placeholder(body: str) -> bool:
    """True if ``body`` carries no real rule — only HTML comments and whitespace.

    A seeded section (``<!-- add rules here -->``) is not yet a rule; treat it as
    empty so surfaces show nothing until real content accrues."""
    return not _HTML_COMMENT.sub("", body).strip()


@dataclass
class Constitution:
    """Parsed constitution: the ``global`` body and a map of scope → section body."""

    global_body: str | None = None
    sections: dict[str, str] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return self.global_body is None and not self.sections


def parse(text: str) -> Constitution:
    """Split ``text`` by top-level ``##`` headings, isolating the ``global`` scope."""
    scopes: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        m = _HEADING.match(line)
        if m:
            current = m.group(1)
            scopes.setdefault(current, [])
            continue
        if current is not None:
            scopes[current].append(line)

    global_body: str | None = None
    sections: dict[str, str] = {}
    for scope, body_lines in scopes.items():
        body = "\n".join(body_lines).strip()
        if _is_placeholder(body):
            # A comment-only / empty section is not yet a rule — omit it so surfaces
            # advertise a scope (or global rules) only once real content lands.
            continue
        if scope == GLOBAL_SCOPE:
            global_body = body
        else:
            sections[scope] = body
    return Constitution(global_body=global_body, sections=sections)


def read(path: Path) -> Constitution:
    """Read + parse the constitution at ``path``; an absent file parses to empty."""
    if not path.exists():
        return Constitution()
    return parse(path.read_text(encoding="utf-8"))


__all__ = ["GLOBAL_SCOPE", "Constitution", "parse", "read"]
