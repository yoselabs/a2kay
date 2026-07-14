"""Change 5 (id-link-format): canonical_id — numeric ids are padding-insensitive."""

from __future__ import annotations

import pytest

from a2kay.core.links import canonical_id, iter_body_wikilinks, link_anchor


def _anchors(body: str) -> list[str]:
    return [m.group(1).strip() for m in iter_body_wikilinks(body)]


def test_body_wikilink_in_plain_prose_is_yielded() -> None:
    assert _anchors("See [[research/152]] and [[Robin Vale]].") == ["research/152", "Robin Vale"]


def test_inline_code_wikilink_is_skipped() -> None:
    # A [[...]] inside `code` is a syntax example, not a link (PKM research about wikilinks).
    assert _anchors("The convention is `[[me]]` / `[[Me]]`.") == []


def test_fenced_code_wikilinks_are_skipped() -> None:
    body = "Real [[project/136]] here.\n\n```\nexample: [[me]] and [[wikilinks]]\n```\n\nAlso [[research/1]]."
    assert _anchors(body) == ["project/136", "research/1"]


def test_mixed_real_and_example_links() -> None:
    # Real link kept; the backtick-wrapped example dropped.
    assert _anchors("Rewrites every `[[link]]` when renaming [[person/56]].") == ["person/56"]


def test_tilde_fence_is_respected() -> None:
    assert _anchors("~~~\n[[example]]\n~~~\n[[real/9]]") == ["real/9"]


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
