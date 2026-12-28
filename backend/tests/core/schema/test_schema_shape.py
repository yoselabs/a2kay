from __future__ import annotations

import pytest
from pydantic import ValidationError

from a2kay.core.schema import EntityType, IdSpec, is_machine_label
from a2kay.core.vault_placement import infer_shape


def test_declared_shape_is_authoritative() -> None:
    assert (
        EntityType(id=IdSpec(type="number"), name="numbered", file_pattern="Projects/{id}-{slug}/README.md", shape="container").shape
        == "container"
    )


def test_a_kind_without_shape_is_refused() -> None:
    with pytest.raises(ValidationError):
        EntityType(id=IdSpec(type="slug"), name="numbered", file_pattern="Notes/{slug}.md")  # type: ignore[call-arg]


def test_infers_container_when_node_owns_a_folder() -> None:
    assert infer_shape("Projects/{id}-{slug}/README.md") == "container"
    assert infer_shape("Researches/{id}-{slug}/readme.md") == "container"
    assert infer_shape("People/{id}-{slug}/README.md") == "container"


def test_infers_leaf_for_flat_files_and_parent_nested_singletons() -> None:
    assert infer_shape("{parent_path}/decisions/{n:04}-{slug}.md") == "leaf"
    assert infer_shape("Notes/{slug}.md") == "leaf"
    assert infer_shape("People/{id}-x.md") == "leaf"
    assert infer_shape("{parent_path}/timeline.md") == "leaf"
    assert infer_shape("Profile/me.md") == "leaf"


def test_parent_path_placeholder_never_makes_a_container() -> None:
    assert infer_shape("{parent_path}/scoping/{slug}.md") == "leaf"
    assert infer_shape("Areas/{id}-{slug}/README.md") == "container"


@pytest.mark.parametrize(
    ("label", "machine"),
    [
        ("S1", True),
        ("S0", True),
        ("s12", True),
        ("others", True),
        ("P17", True),
        ("p3", True),
        ("P1a", False),
        ("P", False),
        ("Sam", False),
        ("S1a", False),
        ("me", False),
        ("Dana Reyes", False),
    ],
)
def test_machine_labels_are_the_recorders_diarized_tracks(label: str, machine: bool) -> None:
    assert is_machine_label(label) is machine
