from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def test_a_prefix_of_an_alias_names_the_alias(c: Components) -> None:
    run(c.entity_router.create(type_="research", id_="166", title="Agent factory", fields={"aliases": ["Yose Factory"]}, body="Notes."))
    row = run(c.graph_router.query(text="yose fac")).items[0]
    assert (row.ref, row.alias) == ("research/166", "Yose Factory")
