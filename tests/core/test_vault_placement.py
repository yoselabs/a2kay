"""``VaultPlacement`` — the half of a type that answers "where" (a2kay-641.6).

Every question here was previously asked at a call site by pairing
``schema.file_pattern`` with ``core.file_pattern`` by hand, or — for ``needs_parent``
and ``mints_numeric_id`` — by testing the pattern string for a brace spelling.
"""

from __future__ import annotations

import pytest

from a2kay.core.schema import EntityType
from a2kay.core.vault_placement import VaultPlacement, infer_shape

_CONTAINER = VaultPlacement(pattern="Projects/{id}-{slug}/README.md", shape="container")
_LEAF = VaultPlacement(pattern="Notes/{slug}.md", shape="leaf")
_NESTED = VaultPlacement(pattern="{parent_path}/decisions/{n:04}-{slug}.md", shape="leaf")
_SINGLETON = VaultPlacement(pattern="Profile/me.md", shape="leaf")


def test_path_for_fills_the_pattern() -> None:
    assert _CONTAINER.path_for({"id": "136", "slug": "a2kay"}) == "Projects/136-a2kay/README.md"
    assert _NESTED.path_for({"parent_path": "Projects/136-a2kay", "n": 7, "slug": "use-duckdb"}) == (
        "Projects/136-a2kay/decisions/0007-use-duckdb.md"
    )


def test_match_is_the_inverse_of_path_for() -> None:
    captures = _CONTAINER.match("Projects/136-a2kay/README.md")
    assert captures is not None
    assert captures == {"id": "136", "slug": "a2kay"}
    assert _CONTAINER.path_for(captures) == "Projects/136-a2kay/README.md"


def test_match_returns_none_for_another_types_path() -> None:
    assert _CONTAINER.match("Notes/hello.md") is None


def test_needs_parent_is_the_parent_path_placeholder() -> None:
    assert _NESTED.needs_parent
    assert not _CONTAINER.needs_parent
    assert not _SINGLETON.needs_parent


def test_mints_numeric_id_needs_a_slot_to_put_a_number_in() -> None:
    assert _CONTAINER.mints_numeric_id  # {id}
    assert _NESTED.mints_numeric_id  # {n:04}
    assert not _LEAF.mints_numeric_id, "a slug-only type has nowhere to write a minted number"
    assert not _SINGLETON.mints_numeric_id


def test_is_container_reads_the_resolved_shape() -> None:
    assert _CONTAINER.is_container
    assert not _NESTED.is_container


def test_directory_hint_is_the_fixed_head() -> None:
    assert _CONTAINER.directory_hint() == "Projects/"
    assert _LEAF.directory_hint() == "Notes/"
    # No fixed head: "under its parent" is the honest answer, and the pattern says it.
    assert _NESTED.directory_hint() == "{parent_path}/decisions/{n:04}-{slug}.md"


def test_specificity_counts_literal_characters() -> None:
    assert _CONTAINER.specificity > _LEAF.specificity


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("Projects/{id}-{slug}/README.md", "container"),
        ("People/{slug}/README.md", "container"),
        ("Notes/{slug}.md", "leaf"),
        ("{parent_path}/timeline.md", "leaf"),
        ("{parent_path}/decisions/{n:04}-{slug}.md", "leaf"),
        ("Profile/me.md", "leaf"),
    ],
)
def test_infer_shape_asks_whether_the_type_owns_a_folder(pattern: str, expected: str) -> None:
    assert infer_shape(pattern) == expected


def test_a_types_placement_comes_from_its_authored_keys() -> None:
    """No ontology format change: ``placement`` is derived, not a second declaration."""
    schema = EntityType(name="project", file_pattern="Projects/{id}-{slug}/README.md", when_to_use="x")
    assert schema.placement.pattern == schema.file_pattern
    assert schema.placement.shape == schema.effective_shape() == "container"


def test_a_declared_shape_wins_over_the_inferred_one() -> None:
    schema = EntityType(name="odd", file_pattern="Odd/{slug}.md", shape="container", when_to_use="x")
    assert infer_shape(schema.file_pattern) == "leaf"
    assert schema.placement.is_container, "the declared shape is what placement reports"
