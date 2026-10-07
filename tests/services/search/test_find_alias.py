"""A name row reached through an alias says which alias (find-shows-the-alias).

An old code (``P168``) is an alias of an entity whose id differs (``project/166``). A row
that only said ``match: name`` read to a weaker model as "no P168, closest is 166".
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")


def test_a_row_found_by_alias_names_the_alias(c: Components) -> None:
    run(c.entity_router.create(type_="research", id_="166", title="Agent factory", fields={"aliases": ["P168"]}, body="Notes."))
    row = run(c.graph_router.query(text="p168")).items[0]
    assert (row.ref, row.match, row.alias) == ("research/166", "name", "P168")


def test_a_row_found_by_title_or_ref_names_no_alias(c: Components) -> None:
    run(c.entity_router.create(type_="research", id_="166", title="Agent factory", fields={"aliases": ["P168"]}, body="Notes."))
    for text in ("Agent factory", "research/166", "agent fact"):
        assert run(c.graph_router.query(text=text)).items[0].alias is None


def test_a_prefix_of_an_alias_names_the_alias(c: Components) -> None:
    run(c.entity_router.create(type_="research", id_="166", title="Agent factory", fields={"aliases": ["Yose Factory"]}, body="Notes."))
    row = run(c.graph_router.query(text="yose fac")).items[0]
    assert (row.ref, row.alias) == ("research/166", "Yose Factory")
