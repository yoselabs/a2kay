"""Composition accessor + valid-parents derivation (ADR 0027, strict-kind-fields)."""

from __future__ import annotations

from a2kay.core.schema import EntityType, parse_cardinality, valid_parents


def _project() -> EntityType:
    return EntityType(
        name="project",
        file_pattern="Projects/{id}-{slug}/README.md",
        shape="container",
        children={"timeline": "1", "decision": "0..n", "scoping_doc": "0..1", "note": "1..n"},
    )


def test_parse_cardinality_all_four_tokens() -> None:
    assert parse_cardinality("1") == (1, 1)
    assert parse_cardinality("0..1") == (0, 1)
    assert parse_cardinality("0..n") == (0, None)
    assert parse_cardinality("1..n") == (1, None)


def test_composition_maps_child_to_min_max_kind() -> None:
    comp = _project().composition()
    assert comp["timeline"] == (1, 1, "timeline")
    assert comp["decision"] == (0, None, "decision")
    assert comp["scoping_doc"] == (0, 1, "scoping_doc")
    assert comp["note"] == (1, None, "note")


def test_a_kind_with_no_children_composes_nothing() -> None:
    assert EntityType(name="thing", file_pattern="Things/{slug}.md", shape="leaf").composition() == {}


def test_the_old_relation_lists_are_not_read() -> None:
    raw = {
        "name": "p",
        "file_pattern": "P/{id}/README.md",
        "shape": "container",
        "required_relations": [{"name": "timeline", "type": "timeline", "cardinality": "1"}],
    }
    assert EntityType.model_validate(raw).composition() == {}


def test_valid_parents_derived_from_composition() -> None:
    project = _project()
    research = EntityType(
        name="research", file_pattern="Researches/{id}-{slug}/readme.md", shape="container", children={"decision": "0..n"}
    )
    adr = EntityType(name="decision", file_pattern="{parent_path}/decisions/{n:04}-{slug}.md", shape="leaf")

    assert valid_parents("decision", [project, research, adr]) == ["project", "research"]
    assert valid_parents("timeline", [project, research, adr]) == ["project"]
    assert valid_parents("nonexistent", [project, research, adr]) == []
