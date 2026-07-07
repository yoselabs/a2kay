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

WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]")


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


__all__ = ["WIKILINK_RE", "canonical_id", "link_anchor"]
