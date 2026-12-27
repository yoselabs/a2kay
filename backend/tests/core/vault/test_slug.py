"""``word_slugify``: a slug cut at a word boundary (``core/vault/slug.py``)."""

from __future__ import annotations

import pytest

from a2kay.core.vault.slug import word_slugify


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Risks", "risks"),
        ("Single-dose creatine improves cognitive performance in sleep-deprived adults", "single-dose-creatine-improves-cognitive"),
        ("a" * 47 + " bb cc", "a" * 47),  # the cut falls inside the second word
        ("x" * 60, "x" * 48),  # one word longer than the limit is cut hard
        ("Проект " * 10, "-".join(["proekt"] * 7)),
        ("   ", "untitled"),
    ],
)
def test_a_slug_ends_at_a_whole_word_within_the_limit(title: str, slug: str) -> None:
    assert word_slugify(title) == slug
    assert len(word_slugify(title)) <= 48


def test_a_title_that_fits_is_what_slugify_gives() -> None:
    assert word_slugify("Acme rollout plan, v2") == "acme-rollout-plan-v2"


def test_the_limit_is_a_parameter() -> None:
    assert word_slugify("alpha beta gamma", max_length=9) == "alpha"
