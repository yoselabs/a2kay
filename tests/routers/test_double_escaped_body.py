r"""A caller-side double-escaped body is refused, not stored.

The write path stores `doc.body` verbatim — the engine never escapes — so the
corruption seen in the vault (literal \n and \" instead of newlines and quotes)
came from a body that went through `json.dumps` one time too many. The engine
cannot silently normalize it: a document that legitimately documents escape
sequences would be mangled. So the guard makes the corruption loud instead.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import ValidationError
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


_CORRUPT = r"# Notes\n\nThe clause says \"retention\" applies.\n\nSee the appendix.\n"


def test_create_refuses_a_double_escaped_body(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    with pytest.raises(ValidationError) as err:
        asyncio.run(router.create(type_="project", id_="401", slug="ex", frontmatter={"title": "Ex"}, body=_CORRUPT))
    assert "double_escaped_body" in str(err.value)
    assert not (layout.vault_root / "Projects" / "401-ex" / "README.md").exists()


def test_update_refuses_a_double_escaped_body(tmp_path: Path) -> None:
    router, _layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="402", slug="ex", frontmatter={"title": "Ex"}, body="real body\n"))
    with pytest.raises(ValidationError):
        asyncio.run(router.update(type_="project", id_="402", body=_CORRUPT))


def test_write_distilled_refuses_a_double_escaped_body(tmp_path: Path) -> None:
    router, _layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="403", slug="ex", frontmatter={"title": "Ex"}, body="real\n"))
    with pytest.raises(ValidationError):
        asyncio.run(router.write_distilled(type_="project", id_="403", body=_CORRUPT))


def test_prose_documenting_escape_sequences_is_accepted(tmp_path: Path) -> None:
    """The exact reason this is a guard and not an auto-normalizer."""
    router, layout = _setup(tmp_path)
    body = '# Escapes\n\nUse \\n for a newline and \\" for a quote.\n\nBoth are literal here.\n'
    asyncio.run(router.create(type_="project", id_="404", slug="doc", frontmatter={"title": "Doc"}, body=body))
    assert (layout.vault_root / "Projects" / "404-doc" / "README.md").exists()


def test_a_one_line_body_mentioning_one_escape_is_accepted(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(
        router.create(type_="project", id_="405", slug="tip", frontmatter={"title": "Tip"}, body=r"Use \n to break a line."),
    )
    assert (layout.vault_root / "Projects" / "405-tip" / "README.md").exists()


def test_an_ordinary_body_is_accepted(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="406", slug="ok", frontmatter={"title": "Ok"}, body="# Ok\n\nPlain text.\n"))
    assert (layout.vault_root / "Projects" / "406-ok" / "README.md").exists()


def test_an_empty_body_is_accepted(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="407", slug="empty", frontmatter={"title": "Empty"}, body=""))
    assert (layout.vault_root / "Projects" / "407-empty" / "README.md").exists()
