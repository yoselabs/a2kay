"""Kind ``default_strength`` + evidence ``strength`` field (evidence-strength-and-basis)."""

from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType

_PACKS = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "bootstrap" / "packs"
_YAML = YAML(typ="safe")


def test_meta_schema_accepts_known_tiers() -> None:
    for tier in ("corroborated", "documented"):
        reasons = validate_type_definition(
            {"name": "ev", "file_pattern": "Ev/{slug}.md", "when_to_use": "x", "default_strength": tier},
        )
        assert reasons == []


def test_meta_schema_rejects_out_of_tier_default() -> None:
    reasons = validate_type_definition(
        {"name": "ev", "file_pattern": "Ev/{slug}.md", "when_to_use": "x", "default_strength": "authoritative"},
    )
    assert reasons
    assert any("default_strength" in r for r in reasons)


def test_default_strength_round_trips() -> None:
    raw = {"name": "ev", "file_pattern": "Ev/{slug}.md", "when_to_use": "x", "default_strength": "documented"}

    schema = EntityType.model_validate(raw)

    assert schema.default_strength == "documented"
    assert schema.model_dump(mode="json", by_alias=True)["default_strength"] == "documented"


def test_absent_default_strength_is_none_and_omitted() -> None:
    schema = EntityType.model_validate({"name": "ev", "file_pattern": "Ev/{slug}.md", "when_to_use": "x"})

    assert schema.default_strength is None
    assert "default_strength" not in schema.model_dump(mode="json", by_alias=True)


def test_shipped_artifact_declares_documented_and_strength_field() -> None:
    raw = _YAML.load((_PACKS / "kernel" / "ontology" / "artifact.yml").read_text())
    assert raw["default_strength"] == "documented"
    assert any(f["name"] == "strength" for f in raw["fields"])


def test_shipped_source_declares_corroborated_and_strength_field() -> None:
    """source-and-decision-kinds: a citation ranks one tier below a possessed artifact."""
    for pack in ("kernel", "k"):
        raw = _YAML.load((_PACKS / pack / "ontology" / "source.yml").read_text())
        assert raw["default_strength"] == "corroborated"
        assert any(f["name"] == "strength" for f in raw["fields"])
        assert any(f["name"] == "title" and f["required"] for f in raw["fields"])
