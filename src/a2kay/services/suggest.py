"""Closest matches for a value that names nothing: what a human reads as "did you mean".

The resolver stays exact (ADR 0006, ADR 0030): a suggestion is offered, never bound on.
Two readers ask: ``graph.broken_refs`` for a waiting link, and a refused link field value
(write-values-fit-their-field). One scorer, so both offer the same targets for the same text.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rapidfuzz import fuzz, process

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from a2kay.services.graph_store import Node

#: Most suggestions offered.
LIMIT = 3
#: Weakest match offered, on RapidFuzz's 0..100 scale.
CUTOFF = 60.0


def closest(text: str, choices: Mapping[str, str], *, limit: int = LIMIT) -> list[tuple[str, float]]:
    """The keys of ``choices`` whose label is closest to ``text``, best first, as ``(key, score)``
    with ``score`` in 0..1. Empty when ``text`` or ``choices`` is."""
    if not text or not choices:
        return []
    # rapidfuzz ships `WRatio` as an overloaded function, and its own `_Scorer` protocol
    # accepts only a plain callable — no checker can match an overload set against it. The
    # call is rapidfuzz's documented shape; covered by the tests.
    matches = process.extract(  # pyrefly: ignore[no-matching-overload]
        text, dict(choices), scorer=fuzz.WRatio, limit=limit
    )
    return [(key, round(score / 100.0, 3)) for _label, score, key in matches if score >= CUTOFF]


#: Shortest id tail that is matched as a suffix: a shorter one ends too many ids to say anything.
MIN_SUFFIX = 3


def by_id_suffix(text: str, nodes: Iterable[Node], *, limit: int = LIMIT) -> list[Node]:
    """The ``nodes`` whose id is the last segment of ``text`` or ends with it, the nearest first.

    A ref or a placement path that names nothing often ends in the id of what was meant
    (``person/robin/docs/rota`` for ``doc/harbor-rota``). An id equal to the tail ranks first, then
    the shortest id that ends with it (the least extra), then by ref, so the order is stable.
    """
    tail = text.strip().rsplit("/", maxsplit=1)[-1].lower()
    if len(tail) < MIN_SUFFIX:
        return []
    hits = [n for n in nodes if n.id.lower().endswith(tail)]
    return sorted(hits, key=lambda n: (n.id.lower() != tail, len(n.id), n.anchor))[:limit]


__all__ = ["CUTOFF", "LIMIT", "MIN_SUFFIX", "by_id_suffix", "closest"]
