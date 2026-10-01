"""``move`` relocates what the type's shape says it owns, and nothing more.

``_relocate`` decided container-ness by comparing filenames:

    folder_rooted = old_path.name == new_path.name and old_dir != new_dir

``move`` is id-preserving (ADR 0026/0030 — the comment at the top of the verb says
so), so the basename is always identical and only the parent changes. Every
``{parent_path}``-rooted LEAF therefore looked folder-rooted, and the directory
holding it — with every sibling in it — was moved instead of the file.

``schema.effective_shape()`` answers this correctly and was never asked. The
kernel pack declares both shapes under ``{parent_path}``: ``artifact`` is
``{parent_path}/artifacts/{slug}.md`` (leaf) and ``stage`` is
``{parent_path}/stages/{slug}/README.md`` (container).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, Path]:
    v = build_vault(tmp_path, pack="kernel")
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    run(entity.create(type_="project", id_="alpha", slug="alpha", frontmatter={"title": "Alpha"}))
    run(entity.create(type_="project", id_="beta", slug="beta", frontmatter={"title": "Beta"}))
    return entity, v.layout.vault_root


def test_moving_a_leaf_leaves_its_siblings_where_they_are(tmp_path: Path) -> None:
    entity, root = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", slug="deck", parent="project/alpha", frontmatter={"title": "Deck"}))
    run(entity.create(type_="artifact", id_="memo", slug="memo", parent="project/alpha", frontmatter={"title": "Memo"}))

    out = run(entity.move(type_="artifact", id_="deck", new_parent="project/beta"))

    assert out.new_path == "Projects/beta/artifacts/deck.md"
    assert (root / "Projects/beta/artifacts/deck.md").exists()
    assert (root / "Projects/alpha/artifacts/memo.md").exists(), "a sibling rode along with the move"
    assert not (root / "Projects/beta/artifacts/memo.md").exists()
    assert not (root / "Projects/alpha/artifacts/deck.md").exists()


def test_moving_a_leaf_into_an_occupied_directory_works(tmp_path: Path) -> None:
    """The same bug's second face: with a directory already at the destination the
    directory-level ``replace`` fails mid-verb instead of carrying siblings."""
    entity, root = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", slug="deck", parent="project/alpha", frontmatter={"title": "Deck"}))
    run(entity.create(type_="artifact", id_="brief", slug="brief", parent="project/beta", frontmatter={"title": "Brief"}))

    run(entity.move(type_="artifact", id_="deck", new_parent="project/beta"))

    assert (root / "Projects/beta/artifacts/deck.md").exists()
    assert (root / "Projects/beta/artifacts/brief.md").exists()


def test_moving_a_container_carries_its_nested_children(tmp_path: Path) -> None:
    entity, root = _setup(tmp_path)
    run(entity.create(type_="register", id_="risks", slug="risks", parent="project/alpha", frontmatter={"title": "Risks"}))
    nested = root / "Projects/alpha/registers/risks/notes.md"
    nested.write_text("nested\n")

    out = run(entity.move(type_="register", id_="risks", new_parent="project/beta"))

    assert out.new_path == "Projects/beta/registers/risks/README.md"
    assert (root / "Projects/beta/registers/risks/notes.md").read_text() == "nested\n"
    assert not (root / "Projects/alpha/registers/risks").exists()
