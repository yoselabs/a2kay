"""The shipped task kind: what a commitment says about itself (ADR 0075, amended 2026-11-25)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from a2kay.core.schema import EntityType
from a2kay.services.validation import Entity, ValidationService

_KIND = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "bootstrap" / "plugins" / "kernel" / "ontology" / "task.yml"


def _task() -> EntityType:
    return EntityType.model_validate(YAML(typ="safe").load(_KIND.read_text(encoding="utf-8")))


def _field(name: str):
    return next(f for f in _task().fields if f.name == name)


def test_firmness_is_ordered_unaccepted_hedged_firm() -> None:
    assert _field("firmness").enum_order == ("unaccepted", "hedged", "firm")


def test_proposed_is_a_live_status_and_the_first_one() -> None:
    status = _field("status")
    assert status.enum is not None
    assert status.enum[0] == "proposed"
    assert status.classes is not None
    assert "proposed" in status.classes["live"]
    assert status.default == "open"


@pytest.mark.parametrize(
    ("fields", "checks"),
    [
        pytest.param({"title": "T", "due": "2026-02-06", "due_approximate": True}, [], id="a-guessed-date-is-fine"),
        pytest.param({"title": "T", "due_approximate": False}, [], id="the-flag-off-needs-no-date"),
        pytest.param({"title": "T"}, [], id="absent-means-no"),
        pytest.param({"title": "T", "due_approximate": True}, ["required_field"], id="a-guess-with-no-date-is-refused"),
    ],
)
def test_the_approximate_flag_is_valid_only_with_a_due(fields: dict[str, Any], checks: list[str]) -> None:
    result = ValidationService(schemas={"task": _task()}).validate_entity(Entity(type="task", fields=fields, body="x\n"))
    assert [f.check for f in result.errors] == checks
