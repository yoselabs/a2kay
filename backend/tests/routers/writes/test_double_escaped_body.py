from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import DoubleEscapedBodyError

if TYPE_CHECKING:
    from tests.conftest import Vault


_CORRUPT = r"# Notes\n\nThe clause says \"retention\" applies.\n\nSee the appendix.\n"


def test_write_distilled_refuses_a_double_escaped_body(vault: Vault) -> None:
    router, _layout = vault.entity_router(), vault.layout
    asyncio.run(router.create(type_="project", id_="403", title="Ex", body="real\n"))
    with pytest.raises(DoubleEscapedBodyError):
        asyncio.run(router.write_distilled(ref="project/403", body=_CORRUPT))


@pytest.mark.parametrize(
    ("id_", "title", "body", "folder"),
    [
        pytest.param(
            "404",
            "Doc",
            '# Escapes\n\nUse \\n for a newline and \\" for a quote.\n\nBoth are literal here.\n',
            "404-doc",
            id="prose-documenting-escape-sequences",
        ),
        pytest.param("405", "Tip", r"Use \n to break a line.", "405-tip", id="a-one-line-body-mentioning-one-escape"),
        pytest.param("406", "Ok", "# Ok\n\nPlain text.\n", "406-ok", id="an-ordinary-body"),
    ],
)
def test_a_body_that_is_not_double_escaped_is_accepted(vault: Vault, id_: str, title: str, body: str, folder: str) -> None:
    router, layout = vault.entity_router(), vault.layout
    asyncio.run(router.create(type_="project", id_=id_, title=title, body=body))
    assert (layout.vault_root / "Projects" / folder / "README.md").exists()
