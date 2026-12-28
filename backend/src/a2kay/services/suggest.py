from __future__ import annotations

from typing import TYPE_CHECKING

from rapidfuzz import fuzz, process

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from a2kay.services.graph.store import Node

LIMIT = 3
CUTOFF = 60.0


def closest(text: str, choices: Mapping[str, str], *, limit: int = LIMIT) -> list[tuple[str, float]]:
    if not text or not choices:
        return []
    matches = process.extract(  # pyrefly: ignore[no-matching-overload]
        text, dict(choices), scorer=fuzz.WRatio, limit=limit
    )
    return [(key, round(score / 100.0, 3)) for _label, score, key in matches if score >= CUTOFF]


MIN_SUFFIX = 3


def by_id_suffix(text: str, nodes: Iterable[Node], *, limit: int = LIMIT) -> list[Node]:
    tail = text.strip().rsplit("/", maxsplit=1)[-1].lower()
    if len(tail) < MIN_SUFFIX:
        return []
    hits = [n for n in nodes if n.id.lower().endswith(tail)]
    return sorted(hits, key=lambda n: (n.id.lower() != tail, len(n.id), n.anchor))[:limit]


__all__ = ["CUTOFF", "LIMIT", "MIN_SUFFIX", "by_id_suffix", "closest"]
