"""The ranked evidence-strength scale + basis derivation (evidence-strength-and-basis)."""

from __future__ import annotations

from a2kay.core.basis import KNOWN_STRENGTHS, STRENGTH_TIERS, basis_from_strengths


def test_tiers_are_ordered_weakest_first() -> None:
    assert STRENGTH_TIERS == ("asserted", "corroborated", "documented")
    assert frozenset({"corroborated", "documented"}) == KNOWN_STRENGTHS


def test_no_evidence_floors_at_asserted() -> None:
    assert basis_from_strengths([]) == "asserted"
    assert basis_from_strengths([None, None]) == "asserted"


def test_strongest_evidence_wins() -> None:
    assert basis_from_strengths(["corroborated", "documented"]) == "documented"
    assert basis_from_strengths(["documented", "corroborated"]) == "documented"
    assert basis_from_strengths(["corroborated"]) == "corroborated"


def test_unknown_tokens_are_ignored() -> None:
    assert basis_from_strengths(["authoritative", None, "corroborated"]) == "corroborated"
    assert basis_from_strengths(["nonsense"]) == "asserted"
