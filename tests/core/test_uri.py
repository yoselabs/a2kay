from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from a2kay.core import uri


def test_build_and_str_roundtrip() -> None:
    u = uri.build("project", "P136")
    assert str(u) == "kay://entity/project/P136"


def test_parse_extracts_type_and_id() -> None:
    u = uri.parse("kay://entity/research/R136")
    assert u.entity_type == "research"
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
        u.entity_type = "other"  # type: ignore[misc]
