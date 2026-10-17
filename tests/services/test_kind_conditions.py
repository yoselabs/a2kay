"""A kind may require something when a field has a value (ontology-v2 D9).

P160's `audit.py` checked these by hand ("a refuted hypothesis names what refuted it");
declared on the kind, every write is checked the same way.
"""

from __future__ import annotations

import pytest

from a2kay.core.entity import Entity
from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import Condition, EntityType, FieldSpec, IdSpec
from a2kay.services.validation import ValidationService

_ASSESSMENT = EntityType(
    id=IdSpec(type="slug"),
    name="assessment",
    file_pattern="Assessments/{slug}.md",
    shape="leaf",
    fields=(
        FieldSpec(name="title", type="string", required=True),
        FieldSpec(name="status", type="string", enum=("open", "refuted", "retired")),
        FieldSpec(name="horizon", type="string", enum=("ongoing", "bounded")),
        FieldSpec(name="refuted_by", type="list[string]"),
        FieldSpec(name="counter_evidence", type="list[string]"),
        FieldSpec(name="reason", type="string"),
    ),
    conditions=(
        Condition(when={"status": "refuted"}, require_one_of=("refuted_by", "counter_evidence")),
        Condition(when={"status": "retired"}, require=("reason",)),
        Condition(when={"status": ["refuted", "retired"]}, require_section="Trail"),
        Condition(when={"horizon": "ongoing"}, disallow={"status": ["retired"]}),
    ),
)


def _errors(fields: dict[str, object], body: str = "") -> list[tuple[str, str]]:
    entity = Entity(type="assessment", id="c", fields={"title": "X", **fields}, body=body)
    result = ValidationService(schemas={"assessment": _ASSESSMENT}).validate_entity(entity)
    return [(f.check, f.reason) for f in result.errors]


def test_refuted_with_neither_field_is_refused() -> None:
    errors = _errors({"status": "refuted"}, body="## Trail\n- refuted\n")
    assert [c for c, _ in errors] == ["required_field"]
    assert "refuted_by" in errors[0][1]
    assert "counter_evidence" in errors[0][1]
    assert "status is refuted" in errors[0][1]


@pytest.mark.parametrize(
    ("fields", "body"),
    [
        pytest.param(
            {"status": "refuted", "counter_evidence": ["[[observation/x]]"]}, "## Trail\n- x\n", id="refuted-with-one-of-them-passes"
        ),
        pytest.param({"status": "open"}, "", id="no-condition-fires-when-the-field-differs"),
    ],
)
def test_refuted_with_one_of_them_passes(fields: dict[str, object], body: str) -> None:
    assert _errors(fields, body=body) == []


def test_an_empty_list_is_not_content() -> None:
    assert [c for c, _ in _errors({"status": "refuted", "refuted_by": []}, body="## Trail\n")] == ["required_field"]


def test_require_names_each_missing_field() -> None:
    assert _errors({"status": "retired"}, body="## Trail\n") == [("required_field", "missing:reason (required when status is retired)")]


def test_a_required_section_must_be_in_the_body() -> None:
    errors = _errors({"status": "retired", "reason": "moot"}, body="no trail here\n")
    assert [c for c, _ in errors] == ["missing_section"]
    assert "## Trail" in errors[0][1]


def test_a_disallowed_value_is_an_invalid_status() -> None:
    errors = _errors({"horizon": "ongoing", "status": "retired", "reason": "x"}, body="## Trail\n")
    assert [c for c, _ in errors] == ["invalid_status"]
    assert "horizon is ongoing" in errors[0][1]


def test_meta_schema_refuses_a_condition_on_an_unknown_field() -> None:
    raw = {
        "name": "assessment",
        "file_pattern": "Assessments/{slug}.md",
        "id": {"type": "slug"},
        "shape": "leaf",
        "when_to_use": "x",
        "fields": [{"name": "status", "type": "string"}],
        "conditions": [{"when": {"status": "refuted"}, "require": ["refuted_by"]}],
    }
    assert any("refuted_by" in r for r in validate_type_definition(raw))
