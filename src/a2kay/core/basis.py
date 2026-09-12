"""The ranked evidence-strength scale and basis derivation (evidence-strength-and-basis).

A statement's ``basis`` is *derived* from its evidence, never authored (parent
sequence D1: best-evidence-wins, un-fakeable by assertion). Strength is a property
of each evidence entity; ``basis`` is the strongest strength over a statement's
resolved evidence, floored at ``asserted`` when there is none.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

# Ascending: asserted < corroborated < documented. ``asserted`` is the basis floor
# (no resolved evidence); the two stronger tiers are the authorable/declarable
# evidence strengths.
STRENGTH_TIERS: tuple[str, ...] = ("asserted", "corroborated", "documented")

# The subset a kind default or an authored ``strength`` field may carry — the
# evidence tiers above the floor. ``asserted`` is a derived basis value, not an
# evidence strength one authors.
KNOWN_STRENGTHS: frozenset[str] = frozenset(STRENGTH_TIERS[1:])


def basis_from_strengths(strengths: Iterable[str | None]) -> str:
    """The derived basis: the strongest tier among ``strengths``, else ``asserted``.

    Unknown tokens and ``None`` are ignored (defensive, mirroring the indexer's
    tolerance of malformed input), so a statement with no resolved evidence — or only
    strengthless evidence — floors at ``asserted``.
    """
    ranks = [STRENGTH_TIERS.index(s) for s in strengths if s in STRENGTH_TIERS]
    return STRENGTH_TIERS[max(ranks)] if ranks else "asserted"


__all__ = ["KNOWN_STRENGTHS", "STRENGTH_TIERS", "basis_from_strengths"]
