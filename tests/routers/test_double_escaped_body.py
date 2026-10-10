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

from a2kay.core.typed_errors import DoubleEscapedBodyError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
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
    with pytest.raises(DoubleEscapedBodyError) as err:
        asyncio.run(router.create(type_="project", id_="401", title="Ex", body=_CORRUPT))
    assert "double_escaped_body" in str(err.value)
    assert not (layout.vault_root / "Projects" / "401-ex" / "README.md").exists()


def test_update_refuses_a_double_escaped_body(tmp_path: Path) -> None:
    router, _layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="402", title="Ex", body="real body\n"))
    version = asyncio.run(router.read(ref="project/402")).meta.version
    with pytest.raises(DoubleEscapedBodyError):
        asyncio.run(router.update(ref="project/402", version=version, body=_CORRUPT))


def test_write_distilled_refuses_a_double_escaped_body(tmp_path: Path) -> None:
    router, _layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_="403", title="Ex", body="real\n"))
    with pytest.raises(DoubleEscapedBodyError):
        asyncio.run(router.write_distilled(ref="project/403", body=_CORRUPT))


@pytest.mark.parametrize(
    ("id_", "title", "body", "folder"),
    [
        # The exact reason this is a guard and not an auto-normalizer.
        pytest.param(
            "404",
            "Doc",
            '# Escapes\n\nUse \\n for a newline and \\" for a quote.\n\nBoth are literal here.\n',
            "404-doc",
            id="prose-documenting-escape-sequences",
        ),
        pytest.param("405", "Tip", r"Use \n to break a line.", "405-tip", id="a-one-line-body-mentioning-one-escape"),
        pytest.param("406", "Ok", "# Ok\n\nPlain text.\n", "406-ok", id="an-ordinary-body"),
        pytest.param("407", "Empty", "", "407-empty", id="an-empty-body"),
    ],
)
def test_a_body_that_is_not_double_escaped_is_accepted(tmp_path: Path, id_: str, title: str, body: str, folder: str) -> None:
    router, layout = _setup(tmp_path)
    asyncio.run(router.create(type_="project", id_=id_, title=title, body=body))
    assert (layout.vault_root / "Projects" / folder / "README.md").exists()
