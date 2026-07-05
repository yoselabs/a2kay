"""Meta-schema validates kind definitions (Change 2, group 3)."""

from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

from a2kay.core.meta_schema import validate_kind_definition

_BOOTSTRAP = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "bootstrap" / "ontology"
_YAML = YAML(typ="safe")


def test_unknown_type_token_rejected() -> None:
    reasons = validate_kind_definition(
        {"name": "bad", "file_pattern": "Bad/{slug}.md", "fields": [{"name": "x", "type": "flurb"}]},
    )
    assert reasons
    assert any("flurb" in r or "type" in r.lower() for r in reasons)


def test_non_array_enum_rejected() -> None:
    reasons = validate_kind_definition(
        {"name": "bad", "file_pattern": "Bad/{slug}.md", "fields": [{"name": "x", "enum": "active"}]},
    )
    assert reasons


def test_empty_enum_rejected() -> None:
    reasons = validate_kind_definition(
        {"name": "bad", "file_pattern": "Bad/{slug}.md", "fields": [{"name": "x", "enum": []}]},
    )
    assert reasons


def test_bad_cardinality_token_rejected() -> None:
    reasons = validate_kind_definition(
        {
            "name": "bad",
            "file_pattern": "Bad/{slug}.md",
            "required_relations": [{"name": "p", "kind": "project", "cardinality": "many"}],
        },
    )
    assert reasons


def test_well_formed_kind_passes() -> None:
    reasons = validate_kind_definition(
        {
            "name": "widget",
            "file_pattern": "Widgets/{slug}.md",
            "when_to_use": "Reach for a widget when you need a widget.",
            "fields": [{"name": "status", "type": "string", "enum": ["a", "b"]}],
        },
    )
    assert reasons == []


def test_missing_when_to_use_rejected() -> None:
    """lean-ontology D-4: every kind MUST declare a non-empty `when_to_use`."""
    reasons = validate_kind_definition({"name": "bad", "file_pattern": "Bad/{slug}.md"})
    assert reasons
    assert any("when_to_use" in r for r in reasons)


def test_empty_when_to_use_rejected() -> None:
    reasons = validate_kind_definition({"name": "bad", "file_pattern": "Bad/{slug}.md", "when_to_use": ""})
    assert reasons
    assert any("when_to_use" in r for r in reasons)


def test_all_bootstrap_kinds_pass_the_meta_schema() -> None:
    yml_files = sorted(_BOOTSTRAP.glob("*.yml"))
    assert len(yml_files) == 10, f"expected 10 bootstrap kinds, found {len(yml_files)}"
    for path in yml_files:
        raw = _YAML.load(path.read_text(encoding="utf-8"))
        assert validate_kind_definition(raw) == [], f"{path.name} failed the meta-schema"
