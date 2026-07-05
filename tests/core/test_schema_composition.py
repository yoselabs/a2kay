"""Composition accessor + valid-parents derivation (ADR 0027, change 1)."""

from __future__ import annotations

from a2kay.core.schema import (
    EntityType,
    RelationSpec,
    parse_cardinality,
    valid_parents,
)


def _project() -> EntityType:
    return EntityType(
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        required_relations=(RelationSpec(name="timeline", entity_type="timeline", cardinality="1"),),
        allowed_relations=(
            RelationSpec(name="adr", entity_type="adr", cardinality="0..n"),
            RelationSpec(name="scoping_doc", entity_type="scoping_doc", cardinality="0..1"),
            RelationSpec(name="note", entity_type="note", cardinality="1..n"),
        ),
    )


def test_parse_cardinality_all_four_tokens() -> None:
    assert parse_cardinality("1") == (1, 1)
    assert parse_cardinality("0..1") == (0, 1)
    assert parse_cardinality("0..n") == (0, None)
    assert parse_cardinality("1..n") == (1, None)


def test_composition_maps_child_to_min_max_relation() -> None:
    comp = _project().composition()
    assert comp["timeline"] == (1, 1, "timeline")
    assert comp["adr"] == (0, None, "adr")
    assert comp["scoping_doc"] == (0, 1, "scoping_doc")
    assert comp["note"] == (1, None, "note")


def test_composition_skips_wildcard_relations() -> None:
    schema = EntityType(
        name="thing",
        file_pattern="Things/{slug}.md",
        allowed_relations=(RelationSpec(name="mentions", entity_type=None, cardinality="0..n"),),
    )
    assert schema.composition() == {}


def test_composition_required_wins_over_allowed_for_same_child() -> None:
    schema = EntityType(
        name="p",
        file_pattern="P/{id}/README.md",
        required_relations=(RelationSpec(name="timeline", entity_type="timeline", cardinality="1"),),
        allowed_relations=(RelationSpec(name="timeline_alt", entity_type="timeline", cardinality="0..n"),),
    )
    assert schema.composition()["timeline"] == (1, 1, "timeline")


def test_valid_parents_derived_from_composition() -> None:
    project = _project()
    research = EntityType(
        name="research",
        file_pattern="Researches/{id}-{slug}/readme.md",
        allowed_relations=(RelationSpec(name="adr", entity_type="adr", cardinality="0..n"),),
    )
    adr = EntityType(name="adr", file_pattern="{parent_path}/decisions/{n:04}-{slug}.md")

    assert valid_parents("adr", [project, research, adr]) == ["project", "research"]
    assert valid_parents("timeline", [project, research, adr]) == ["project"]
    assert valid_parents("nonexistent", [project, research, adr]) == []
