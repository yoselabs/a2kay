from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.services.graph.store import Edge, Node
from a2kay.services.history.sync.disclosure import disclose_files

if TYPE_CHECKING:
    from tests.conftest import Vault


@pytest.mark.parametrize(
    "case",
    [
        "public",
        "private",
        "restricted",
        "unknown_level",
        "broken_frontmatter",
        "unindexed",
        "deleted",
        "outside",
        "missing_parent",
        "broken_parent",
        "deleted_parent",
        "private_parent",
        "restricted_parent",
    ],
)
def test_file_disclosure_requires_a_known_public_containment_chain(vault: Vault, case: str) -> None:
    parent_rel = "Projects/007-harbor/README.md"
    parent_path = vault.root / parent_rel
    parent_path.parent.mkdir(parents=True, exist_ok=True)
    parent_path.write_text("---\ntitle: Harbor\n---\n")
    parent_uri = "kay://entity/project/7"
    parent_level = 1 if case == "private_parent" else 2 if case == "restricted_parent" else 0
    if case != "missing_parent":
        vault.graph.upsert_node(Node(uri=parent_uri, type="project", id="7", path=parent_rel, sensitivity_own=parent_level))
    rel = "Projects/007-harbor/docs/tide.md" if case != "outside" else "../outside.md"
    path = vault.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\ntitle: Tide\n---\n<<<<<<< ours\nMay\n=======\nJune\n>>>>>>> theirs\n")
    uri = "kay://entity/doc/tide"
    own_level = 1 if case == "private" else 2 if case == "restricted" else 0
    if case != "unindexed":
        vault.graph.upsert_node(Node(uri=uri, type="doc", id="tide", path=rel, sensitivity_own=own_level))
        if case != "missing_parent":
            vault.graph.upsert_edge(
                Edge(source_uri=uri, edge_type="contained_in", key="parent", text="harbor", origin="contained_in", target_uri=parent_uri)
            )
    vault.graph.derive_sensitivity({}, everything=True)
    if case == "unknown_level":
        path.write_text("---\nsensitivity: unknown\n---\n")
    elif case == "broken_frontmatter":
        path.write_text("---\n<<<<<<< ours\nsensitivity: restricted\n=======\n>>>>>>> theirs\n---\n")
    elif case == "deleted":
        path.unlink()
    elif case == "broken_parent":
        parent_path.write_text("---\n<<<<<<< ours\nsensitivity: restricted\n=======\n>>>>>>> theirs\n---\n")
    elif case == "deleted_parent":
        parent_path.unlink()
    result = disclose_files(vault.root, [rel], vault.graph, vault.ontology.schemas)
    assert result.count == 1
    assert result.named == ((rel,) if case == "public" else ())


def test_missing_classification_services_withhold_every_name(vault: Vault) -> None:
    for graph, schemas in [(None, vault.ontology.schemas), (vault.graph, None)]:
        result = disclose_files(vault.root, ["Projects/007-harbor/README.md"], graph, schemas)
        assert result.count == 1
        assert result.named == ()
