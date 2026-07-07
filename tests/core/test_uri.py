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
