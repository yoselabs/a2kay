"""Lexical resolution of names: which entity a name means, from where it is written (ADR 0050).

Identity is global: ``decision/256`` is one entity everywhere. A *name* is not: ``ADR 0007`` is
the seventh decision of every project, and a title or alias may repeat across projects. What a
writer means by a name is decided the way a programming language decides what a name means:
look in the writer's own scope, then the scope around it, up to the vault root. The first level
with exactly one match binds; a level with several is ambiguous, and an ``ambiguous_ref`` lists
the candidates. This module is the rule alone: it takes the entities that answer to a text, each
with the scope it sits in, and the writer's levels, and names the winner. Where the candidates
come from (the graph, a visibility filter) is the caller's.

A **scope** is the ref of a parent entity (``project/7``), or ``""`` for the vault root. An
entity sits in the scope of its parent. A writer's **levels** are its own ref (what sits under
it), then its parent's, outward to the root. Only names go through this: a ``type/id`` ref is
exact and never read lexically.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


def choose(candidates: Mapping[str, str], *, levels: Sequence[str] | None) -> tuple[str | None, list[str]]:
    """The one entity a name means from ``levels``, as ``(ref, ambiguous)``.

    ``candidates`` maps the ref of each entity answering to the name to the scope it sits in.
    ``levels`` is the writer's scopes, innermost first and ending with the root ``""``; ``None``
    when nobody is writing (a read over the wire), which looks at the vault root first. When no
    level has a match, the one entity answering anywhere in the vault binds, if there is one.

    ``ambiguous`` is empty when something bound or nothing matched, and holds the competing
    refs otherwise, sorted, so the answer never depends on the order they were found in.
    """
    for level in levels if levels is not None else [""]:
        at_level = sorted(ref for ref, scope in candidates.items() if scope == level)
        if len(at_level) == 1:
            return at_level[0], []
        if at_level:
            return None, at_level
    # Nothing sits in any scope the writer can see: a name only one entity in the vault answers
    # to still binds (a name outside the writer's scopes is no worse than before); several do not.
    found = sorted(candidates)
    return (found[0], []) if len(found) == 1 else (None, found)


__all__ = ["choose"]
