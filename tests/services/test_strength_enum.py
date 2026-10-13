"""The shipped ``artifact`` kind constrains authored ``strength`` to the tier set
and surfaces the allowed values through the ontology description (strength-field-enum)."""

from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

from a2kay.core.schema import EntityType
from a2kay.routers.ontology import _describe
from a2kay.services.validation import Entity, ValidationService

_ARTIFACT_YML = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "bootstrap" / "plugins" / "kernel" / "ontology" / "artifact.yml"


def _artifact_schema():
    return EntityType.model_validate(YAML(typ="safe").load(_ARTIFACT_YML.read_text()))


def _svc() -> ValidationService:
    return ValidationService(schemas={"artifact": _artifact_schema()})


def _checks(result) -> list[str]:
    return [w.check for w in result.warnings] + [e.check for e in result.errors]


def _reasons(result, check: str) -> list[str]:
    return [w.reason for w in result.warnings if w.check == check] + [e.reason for e in result.errors if e.check == check]


def test_out_of_tier_strength_is_rejected() -> None:
    r = _svc().validate_entity(Entity(type="artifact", fields={"title": "X", "strength": "authoritative"}, body=""))
    assert "invalid_value" in _checks(r)
    assert any("strength" in reason for reason in _reasons(r, "invalid_value"))


def test_in_tier_strength_validates_clean() -> None:
    for tier in ("felt", "asserted", "reported", "documented", "measured"):
        r = _svc().validate_entity(Entity(type="artifact", fields={"title": "X", "strength": tier}, body=""))
        assert "invalid_value" not in _checks(r)


def test_absent_strength_validates_clean() -> None:
    r = _svc().validate_entity(Entity(type="artifact", fields={"title": "X"}, body=""))
    assert "type_coerce" not in _checks(r)


def test_allowed_strengths_discoverable_via_describe() -> None:
    desc = _describe(_artifact_schema(), [])
    strength = next(f for f in desc.fields if f.name == "strength")
    assert strength.enum == ["felt", "asserted", "reported", "documented", "measured"]
