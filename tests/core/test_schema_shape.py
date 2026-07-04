"""Shape declaration + inference on KindSchema (shape-and-convert, D-1)."""

from __future__ import annotations

from a2kay.core.schema import KindSchema


def _kind(file_pattern: str, shape: str | None = None) -> KindSchema:
    return KindSchema(name="k", file_pattern=file_pattern, shape=shape)  # type: ignore[arg-type]


def test_declared_shape_is_authoritative() -> None:
    assert _kind("Projects/{id}-{slug}/README.md", shape="container").effective_shape() == "container"
    assert _kind("Notes/{slug}.md", shape="leaf").effective_shape() == "leaf"


def test_shape_defaults_to_none() -> None:
    assert _kind("Notes/{slug}.md").shape is None


def test_infers_container_when_node_owns_a_folder() -> None:
    # The node's own {id}/{slug} lives in a DIRECTORY segment → it owns a folder.
    assert _kind("Projects/{id}-{slug}/README.md").effective_shape() == "container"
    assert _kind("Researches/{id}-{slug}/readme.md").effective_shape() == "container"
    assert _kind("People/{id}-{slug}/README.md").effective_shape() == "container"


def test_infers_leaf_for_flat_files_and_parent_nested_singletons() -> None:
    # id/slug in the basename → flat file.
    assert _kind("{parent_path}/decisions/{n:04}-{slug}.md").effective_shape() == "leaf"
    assert _kind("Notes/{slug}.md").effective_shape() == "leaf"
    assert _kind("People/{id}-x.md").effective_shape() == "leaf"
    # Parent-nested singleton or fixed-name file with no own placeholder → leaf,
    # NOT container: it owns no folder and holds no children.
    assert _kind("{parent_path}/timeline.md").effective_shape() == "leaf"
    assert _kind("Profile/me.md").effective_shape() == "leaf"


def test_parent_path_placeholder_never_makes_a_container() -> None:
    # {parent_path} is the parent's path, not this node's identity.
    assert _kind("{parent_path}/scoping/{slug}.md").effective_shape() == "leaf"
    # Own {id}/{slug} in a folder segment is what makes a container.
    assert _kind("Areas/{id}-{slug}/README.md").effective_shape() == "container"
