from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from a2kay.core import uri
from a2kay.core.typed_errors import InvalidArgumentError


def test_ref_and_str_roundtrip() -> None:
    u = uri.ref("project", "P136")
    assert str(u) == "kay://entity/project/P136"


def test_an_address_canonicalizes_its_id_when_built() -> None:
    """ADR 0032, held by construction: no code path can hold a padded numeric id."""
    assert uri.EntityURI(type="project", id="085") == uri.EntityURI(type="project", id="85")
    assert str(uri.EntityURI(type="project", id="085")) == "kay://entity/project/85"
    assert str(uri.parse("kay://entity/project/085")) == "kay://entity/project/85"
    assert str(uri.ref("project", 85)) == "kay://entity/project/85"


@pytest.mark.parametrize(
    ("type_", "id_"),
    [
        ("Project", "85"),  # uppercase type
        ("", "85"),
        ("project", ""),
        ("project", "a/b"),  # a slash would change the address shape
        ("project", "?"),
    ],
)
def test_a_malformed_address_is_refused_where_it_is_built(type_: str, id_: str) -> None:
    with pytest.raises(InvalidArgumentError):
        uri.EntityURI(type=type_, id=id_)


def test_a_malformed_address_is_an_input_error() -> None:
    """A bad type or id off the wire is the caller's mistake, not a bug."""
    with pytest.raises(InvalidArgumentError) as exc:
        uri.ref("Project", "85")
    assert exc.value.kind == "input"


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
    with pytest.raises(InvalidArgumentError):
        uri.parse(bad)


def test_dataclass_is_frozen() -> None:
    u = uri.ref("note", "n1")
    with pytest.raises(FrozenInstanceError):
        u.type = "other"  # type: ignore[misc]


def test_inline_uri_is_deterministic_and_valid() -> None:
    subj = "kay://entity/company/1"
    a = uri.inline_uri("statement", subj, "Robin's employer")
    b = uri.inline_uri("statement", subj, "Robin's employer")
    assert a == b  # deterministic over (subject, content)
    parsed = uri.parse(a)  # a well-formed kay:// URI
    assert parsed.type == "statement"


def test_inline_uri_normalizes_whitespace() -> None:
    subj = "kay://entity/company/1"
    assert uri.inline_uri("statement", subj, "  a claim  ") == uri.inline_uri("statement", subj, "a claim")


def test_inline_uri_varies_by_subject_and_content() -> None:
    a = uri.inline_uri("statement", "kay://entity/company/1", "a claim")
    assert a != uri.inline_uri("statement", "kay://entity/company/2", "a claim")  # subject differs
    assert a != uri.inline_uri("statement", "kay://entity/company/1", "another claim")  # content differs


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


@pytest.mark.parametrize(
    ("a", "b", "equal"),
    [
        pytest.param("085", "85", True, id="padded-and-unpadded-numeric-are-equal"),
        # A letter-prefixed id is a distinct identity, surfaced as a mismatch, not silently equated.
        pytest.param("P095", "095", False, id="prefixed-id-not-equal-to-bare-number"),
    ],
)
def test_numeric_ids_compare_by_value(a: str, b: str, equal: bool) -> None:
    assert (uri.canonical_id(a) == uri.canonical_id(b)) is equal


def test_an_all_digit_inline_digest_is_still_stable() -> None:
    # A statement id is a hex digest; about 1 in 2,000 is all digits and loses its
    # leading zeros on construction. Every constructor takes that path, so it is stable.
    held = uri.EntityURI(type="statement", id="0123456789012345")
    assert uri.parse(str(held)) == held
