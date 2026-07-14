"""Wikilink parsing — the single source of the `[[anchor|name]]` grammar.

One regex, shared by the graph indexer (edge extraction), the validation
service (ref checks), and the name-resync scan, so the three can never drift
on what a wikilink is.

``group(1)`` is the **anchor** — either a canonical ``type/id`` (the tail of a
``kay://entity/{type}/{id}`` URI, resolved unambiguously) or a bare ``id``/
``title`` (resolved only while globally unambiguous, per ADR 0030). ``group(2)``
is the optional display **name** (sugar; never affects resolution).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]")

_FENCE_RE = re.compile(r"(`{3,}|~{3,})")
_INLINE_CODE_RE = re.compile(r"(`+)(?:.|\n)*?\1")


def _code_ranges(body: str) -> list[tuple[int, int]]:
    """Char ranges covered by fenced code blocks or inline code spans.

    A ``[[wikilink]]`` inside a code span is a *syntax example*, not a link (the
    real KB carries research/decisions *about* wiki-link conventions with literal
    ``[[me]]`` / ``[[wikilinks]]`` in ``code``), so link extraction must skip these
    exactly as Obsidian/CommonMark renderers do.
    """
    ranges: list[tuple[int, int]] = []
    # Fenced blocks first: a ```/~~~ line opens, the next same-marker line closes.
    pos = 0
    fence_marker = ""
    fence_start = 0
    for line in body.splitlines(keepends=True):
        line_end = pos + len(line)
        m = _FENCE_RE.match(line.lstrip())
        if not fence_marker and m:
            fence_marker, fence_start = m.group(1)[0], pos
        elif fence_marker and m and m.group(1)[0] == fence_marker:
            ranges.append((fence_start, line_end))
            fence_marker = ""
        pos = line_end
    if fence_marker:  # unclosed fence runs to EOF
        ranges.append((fence_start, len(body)))
    # Inline code spans outside any fenced block.
    for m in _INLINE_CODE_RE.finditer(body):
        if not any(rs <= m.start() < re_ for rs, re_ in ranges):
            ranges.append((m.start(), m.end()))
    return ranges


def iter_body_wikilinks(body: str) -> Iterator[re.Match[str]]:
    """Yield each body ``[[wikilink]]`` match, skipping those inside code spans.

    The single body-scan the graph indexer (edge extraction) and validation
    (ref checks) share, so a code-span ``[[example]]`` can never become an edge,
    a pending ref, or a broken-ref false positive.
    """
    ranges = _code_ranges(body)
    for match in WIKILINK_RE.finditer(body):
        if any(rs <= match.start() < re_ for rs, re_ in ranges):
            continue
        yield match


def link_anchor(raw: object) -> str:
    """The resolvable anchor of a link string.

    A frontmatter link is authored either as a bare anchor (``"136"``) or wrapped
    (``"[[Robin Vale]]"``, optionally ``"[[anchor|name]]"``). This returns the
    inner anchor (``group(1)``) when the string is a wikilink, else the trimmed
    string as-is — the single place that unwraps a link value before resolution, so
    the indexer never resolves against literal brackets.
    """
    s = str(raw).strip()
    match = WIKILINK_RE.search(s)
    return match.group(1).strip() if match else s


def canonical_id(raw: object) -> str:
    """Canonical identity form of an id — numeric ids are padding-insensitive.

    User decision (2026-07-04): a2kay's numeric ids are incremental integers, so
    an all-digit id collapses to its unpadded integer form (``"085"`` → ``"85"``).
    A folder's zero-padding (``Projects/085-x``) and the frontmatter's bare integer
    (``id: 85``) are therefore the **same** identity, and both ``[[85]]`` and
    ``[[085]]`` resolve to it. A non-numeric id — a slug (``"morgan"``) or a
    letter-prefixed id (``"P095"``) — is returned exact: a letter-bearing id is a
    distinct, non-standard identity, surfaced by ``id_mismatches`` rather than
    silently equated to a bare number.
    """
    s = str(raw).strip()
    return str(int(s)) if s.isdigit() else s


__all__ = ["WIKILINK_RE", "canonical_id", "iter_body_wikilinks", "link_anchor"]
