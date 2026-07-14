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
        required_relations=(RelationSpec(name="timeline", type_="timeline", cardinality="1"),),
        allowed_relations=(
            RelationSpec(name="decision", type_="decision", cardinality="0..n"),
            RelationSpec(name="scoping_doc", type_="scoping_doc", cardinality="0..1"),
            RelationSpec(name="note", type_="note", cardinality="1..n"),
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
    assert comp["decision"] == (0, None, "decision")
    assert comp["scoping_doc"] == (0, 1, "scoping_doc")
    assert comp["note"] == (1, None, "note")


def test_composition_skips_wildcard_relations() -> None:
    schema = EntityType(
        name="thing",
        file_pattern="Things/{slug}.md",
        allowed_relations=(RelationSpec(name="mentions", type_=None, cardinality="0..n"),),
    )
    assert schema.composition() == {}


def test_composition_required_wins_over_allowed_for_same_child() -> None:
    schema = EntityType(
        name="p",
        file_pattern="P/{id}/README.md",
        required_relations=(RelationSpec(name="timeline", type_="timeline", cardinality="1"),),
        allowed_relations=(RelationSpec(name="timeline_alt", type_="timeline", cardinality="0..n"),),
    )
    assert schema.composition()["timeline"] == (1, 1, "timeline")


def test_valid_parents_derived_from_composition() -> None:
    project = _project()
    research = EntityType(
        name="research",
        file_pattern="Researches/{id}-{slug}/readme.md",
        allowed_relations=(RelationSpec(name="decision", type_="decision", cardinality="0..n"),),
    )
    adr = EntityType(name="decision", file_pattern="{parent_path}/decisions/{n:04}-{slug}.md")

    assert valid_parents("decision", [project, research, adr]) == ["project", "research"]
    assert valid_parents("timeline", [project, research, adr]) == ["project"]
    assert valid_parents("nonexistent", [project, research, adr]) == []


# --- relation_names (generic-edge-extraction) --------------------------------


def test_relation_names_merges_allowed_and_required() -> None:
    project = _project()
    names = project.relation_names()
    assert set(names) == {"timeline", "decision", "scoping_doc", "note"}
    assert names["timeline"] == RelationSpec(name="timeline", type_="timeline", cardinality="1")
    assert names["decision"] == RelationSpec(name="decision", type_="decision", cardinality="0..n")


def test_relation_names_empty_for_kind_with_no_relations() -> None:
    schema = EntityType(name="thing", file_pattern="Things/{slug}.md")
    assert schema.relation_names() == {}


def test_relation_names_includes_wildcard_relations() -> None:
    """Unlike composition() (which drops type_=None wildcards, since they name no
    child type), relation_names() must keep them: a wildcard relation still has a
    declared name a frontmatter field can match, so the indexer can still type its
    edge — it just can't infer a target type from it."""
    schema = EntityType(
        name="thing",
        file_pattern="Things/{slug}.md",
        allowed_relations=(RelationSpec(name="mentions", type_=None, cardinality="0..n"),),
    )
    assert set(schema.relation_names()) == {"mentions"}


def test_relation_names_required_wins_over_allowed_for_same_name() -> None:
    schema = EntityType(
        name="p",
        file_pattern="P/{id}/README.md",
        required_relations=(RelationSpec(name="timeline", type_="timeline", cardinality="1"),),
        allowed_relations=(RelationSpec(name="timeline", type_="timeline_alt", cardinality="0..n"),),
    )
    assert schema.relation_names()["timeline"].type_ == "timeline"
