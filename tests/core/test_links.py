"""Change 5 (id-link-format): canonical_id — numeric ids are padding-insensitive."""

from __future__ import annotations

import pytest

from a2kay.core.links import canonical_id, link_anchor


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("085", "85"),  # zero-padded → unpadded
        ("85", "85"),  # already unpadded → unchanged
        ("0", "0"),
        ("152", "152"),
        (85, "85"),  # int input
        ("  085  ", "85"),  # whitespace stripped
        ("morgan", "morgan"),  # slug → exact
        ("P095", "P095"),  # letter-prefixed → exact (non-standard, not equated to 95)
        ("R150", "R150"),
        ("", ""),  # empty → empty (not a number)
        ("a2kay", "a2kay"),
    ],
)
def test_canonical_id(raw: object, expected: str) -> None:
    assert canonical_id(raw) == expected


def test_padded_and_unpadded_numeric_are_equal() -> None:
    assert canonical_id("085") == canonical_id("85")


def test_prefixed_id_not_equal_to_bare_number() -> None:
    # A letter-prefixed id is a distinct identity, surfaced as a mismatch, not silently equated.
    assert canonical_id("P095") != canonical_id("095")


def test_link_anchor_unwraps_wikilink() -> None:
    assert link_anchor("[[Robin Vale]]") == "Robin Vale"
    assert link_anchor("[[research/152|R152]]") == "research/152"  # display name dropped
    assert link_anchor("136") == "136"  # bare anchor unchanged
    assert link_anchor("  spaced  ") == "spaced"
