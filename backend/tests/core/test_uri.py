from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from a2kay.core import uri
from a2kay.core.typed_errors import InvalidArgumentError


def test_ref_and_str_roundtrip() -> None:
    u = uri.ref("project", "P136")
    assert str(u) == "kay://entity/project/P136"


def test_an_address_canonicalizes_its_id_when_built() -> None:
    assert uri.EntityURI(type="project", id="085") == uri.EntityURI(type="project", id="85")
    assert str(uri.EntityURI(type="project", id="085")) == "kay://entity/project/85"
    assert str(uri.parse("kay://entity/project/085")) == "kay://entity/project/85"
    assert str(uri.ref("project", 85)) == "kay://entity/project/85"


@pytest.mark.parametrize(
    ("type_", "id_"),
    [
        ("Project", "85"),
        ("", "85"),
        ("project", ""),
        ("project", "a/b"),
        ("project", "?"),
    ],
)
def test_a_malformed_address_is_refused_where_it_is_built(type_: str, id_: str) -> None:
    with pytest.raises(InvalidArgumentError):
        uri.EntityURI(type=type_, id=id_)


def test_a_malformed_address_is_an_input_error() -> None:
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
        "kay://entity/Project/P136",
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
    subj = "kay://entity/org/1"
    a = uri.inline_uri("statement", subj, "Robin's employer")
    b = uri.inline_uri("statement", subj, "Robin's employer")
    assert a == b
    parsed = uri.parse(a)
    assert parsed.type == "statement"


def test_inline_uri_normalizes_whitespace() -> None:
    subj = "kay://entity/org/1"
    assert uri.inline_uri("statement", subj, "  a claim  ") == uri.inline_uri("statement", subj, "a claim")


def test_inline_uri_varies_by_subject_and_content() -> None:
    a = uri.inline_uri("statement", "kay://entity/org/1", "a claim")
    assert a != uri.inline_uri("statement", "kay://entity/org/2", "a claim")
    assert a != uri.inline_uri("statement", "kay://entity/org/1", "another claim")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("085", "85"),
        ("85", "85"),
        ("0", "0"),
        ("152", "152"),
        (85, "85"),
        ("  085  ", "85"),
        ("morgan", "morgan"),
        ("P095", "P095"),
        ("R150", "R150"),
        ("", ""),
        ("a2kay", "a2kay"),
    ],
)
def test_canonical_id(raw: object, expected: str) -> None:
    assert uri.canonical_id(raw) == expected


@pytest.mark.parametrize(
    ("a", "b", "equal"),
    [
        pytest.param("085", "85", True, id="padded-and-unpadded-numeric-are-equal"),
        pytest.param("P095", "095", False, id="prefixed-id-not-equal-to-bare-number"),
    ],
)
def test_numeric_ids_compare_by_value(a: str, b: str, equal: bool) -> None:
    assert (uri.canonical_id(a) == uri.canonical_id(b)) is equal


def test_an_all_digit_inline_digest_is_still_stable() -> None:
    held = uri.EntityURI(type="statement", id="0123456789012345")
    assert uri.parse(str(held)) == held
