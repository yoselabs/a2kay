from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from a2kay.core import uri


def test_build_and_str_roundtrip() -> None:
    u = uri.build("project", "P136")
    assert str(u) == "kay://entity/project/P136"


def test_parse_extracts_type_and_id() -> None:
    u = uri.parse("kay://entity/research/R136")
    assert u.type == "research"
    assert u.id == "R136"


@pytest.mark.parametrize(
    "bad",
    [
        "kay://other/project/P136",
        "http://entity/project/P136",
        "kay://entity/Project/P136",  # uppercase type not allowed
        "kay://entity/project/",
        "kay://entity//P136",
        "",
    ],
)
def test_parse_rejects_bad_input(bad: str) -> None:
    with pytest.raises(uri.URIError):
        uri.parse(bad)


def test_dataclass_is_frozen() -> None:
    u = uri.build("note", "n1")
    with pytest.raises(FrozenInstanceError):
        u.type = "other"  # type: ignore[misc]


def test_statement_uri_is_deterministic_and_valid() -> None:
    subj = "kay://entity/company/1"
    a = uri.statement_uri(subj, "Robin's employer")
    b = uri.statement_uri(subj, "Robin's employer")
    assert a == b  # deterministic over (subject, content)
    parsed = uri.parse(a)  # a well-formed kay:// URI
    assert parsed.type == uri.STATEMENT_TYPE


def test_statement_uri_normalizes_whitespace() -> None:
    subj = "kay://entity/company/1"
    assert uri.statement_uri(subj, "  a claim  ") == uri.statement_uri(subj, "a claim")


def test_statement_uri_varies_by_subject_and_content() -> None:
    a = uri.statement_uri("kay://entity/company/1", "a claim")
    assert a != uri.statement_uri("kay://entity/company/2", "a claim")  # subject differs
    assert a != uri.statement_uri("kay://entity/company/1", "another claim")  # content differs


# --- canonical_id — numeric ids are padding-insensitive (change 5, id-link-format).
# Moved here with the function when core/links.py was retired for the shelf's
# any-markdown: the wikilink grammar is generic, this identity rule is a2kay's.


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
    assert uri.canonical_id(raw) == expected


def test_padded_and_unpadded_numeric_are_equal() -> None:
    assert uri.canonical_id("085") == uri.canonical_id("85")


def test_prefixed_id_not_equal_to_bare_number() -> None:
    # A letter-prefixed id is a distinct identity, surfaced as a mismatch, not silently equated.
    assert uri.canonical_id("P095") != uri.canonical_id("095")


def test_canonical_id_feeds_the_uri_builder() -> None:
    # Why it moved next to the scheme: every builder call canonicalizes first, so
    # Projects/085-x and a frontmatter `id: 85` address one node.
    assert str(uri.build("project", uri.canonical_id("085"))) == "kay://entity/project/85"
