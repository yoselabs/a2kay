"""EntityRouter.list_ resolves summary title through the kind's label field + aliases (entity-crud spec)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout)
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


def _write(path: Path, frontmatter: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}\n---\n", encoding="utf-8")


def test_list_summary_titles_from_name_alias(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    # Author a note directly on disk using the legacy `name:` label (read-side alias).
    _write(layout.vault_root / "Notes" / "legacy-idea.md", "kind: note\nname: Legacy Idea\n")
    page = asyncio.run(router.list_(kind="note"))
    titles = {item.title for item in page.items}
    assert "Legacy Idea" in titles


def test_list_summary_null_when_label_absent(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _write(layout.vault_root / "Notes" / "no-label.md", "kind: note\n")
    page = asyncio.run(router.list_(kind="note"))
    item = next(i for i in page.items if i.id == "no-label")
    assert item.title is None


def test_create_writes_canonical_title_not_name(tmp_path: Path) -> None:
    """Aliases are read-side only (design D-2): create still writes the canonical key."""
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(kind="note", slug="on-disk", frontmatter={"title": "On Disk"}))
    text = (layout.vault_root / "Notes" / "on-disk.md").read_text(encoding="utf-8")
    assert "title: On Disk" in text
    assert "name:" not in text
