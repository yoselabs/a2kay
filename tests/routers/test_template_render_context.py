"""Template placeholders resolve from the caller, never from their own text.

A template value like ``title: "{{ title }}"`` seeded the render context with its
own unresolved text, so a create that did not supply ``title`` wrote the literal
``{{ title }}`` into the entity — and the required-field check accepted it,
because a literal placeholder is a non-empty string. The verb's own ``parent``
param never reached the context at all, so ``parent: "{{ parent }}"`` survived
verbatim on every scoping_doc.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core import frontmatter_io
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(
        vault_root=layout.vault_root,
        ontology=ontology,
        validation=validation,
        graph=graph,
        instance="kay-test",
    )
    return router, layout


def _make_project(router: EntityRouter, *, id_: str = "137", slug: str = "ex") -> None:
    asyncio.run(router.create(type_="project", id_=id_, slug=slug, frontmatter={"title": "Ex"}))


def test_omitted_title_blanks_instead_of_writing_its_own_placeholder(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="201", slug="untitled"))
    doc = frontmatter_io.read(layout.vault_root / "Projects" / "201-untitled" / "README.md")
    assert doc.frontmatter.get("title") != "{{ title }}"
    assert "{{" not in str(doc.frontmatter.get("title", ""))


def test_omitted_title_leaves_no_placeholder_in_the_body(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="202", slug="untitled"))
    doc = frontmatter_io.read(layout.vault_root / "Projects" / "202-untitled" / "README.md")
    assert "{{" not in doc.body


def test_the_parent_verb_param_reaches_the_template(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _make_project(router)
    asyncio.run(
        router.create(type_="scoping_doc", slug="brief", parent="project/137", frontmatter={"title": "Brief"}),
    )
    doc = frontmatter_io.read(layout.vault_root / "Projects" / "137-ex" / "scoping" / "brief.md")
    assert doc.frontmatter["parent"] == "project/137"


def test_now_placeholder_resolves_to_the_create_stamp(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _make_project(router, id_="138", slug="ex2")
    asyncio.run(
        router.create(type_="scoping_doc", slug="brief", parent="project/138", frontmatter={"title": "Brief"}),
    )
    doc = frontmatter_io.read(layout.vault_root / "Projects" / "138-ex2" / "scoping" / "brief.md")
    assert doc.frontmatter["created"] == doc.frontmatter["updated"]
    assert str(doc.frontmatter["created"]).endswith("Z")


def test_a_supplied_title_still_wins(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="203", slug="named", frontmatter={"title": "Real Title"}))
    doc = frontmatter_io.read(layout.vault_root / "Projects" / "203-named" / "README.md")
    assert doc.frontmatter["title"] == "Real Title"
    assert "Real Title" in doc.body


def test_emitted_companion_still_resolves_the_shared_create_stamp(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="204", slug="ex", frontmatter={"title": "Ex"}))
    timeline = frontmatter_io.read(layout.vault_root / "Projects" / "204-ex" / "timeline.md")
    assert "{{" not in timeline.body
    assert timeline.frontmatter["created"][:4].isdigit()
