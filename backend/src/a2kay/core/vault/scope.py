from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


def choose(candidates: Mapping[str, str], *, levels: Sequence[str] | None) -> tuple[str | None, list[str]]:
    for level in levels if levels is not None else [""]:
        at_level = sorted(ref for ref, scope in candidates.items() if scope == level)
        if len(at_level) == 1:
            return at_level[0], []
        if at_level:
            return None, at_level
    found = sorted(candidates)
    return (found[0], []) if len(found) == 1 else (None, found)


__all__ = ["choose"]
