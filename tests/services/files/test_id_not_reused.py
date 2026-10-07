"""A deleted entity's number is never minted again (ids-never-reused).

``mint_id`` was the graph's highest id + 1, so deleting the newest capture freed its number:
``capture/386`` was created, deleted and created again, and git history showed two unrelated
entities under one ref.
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


def _capture(c: Components, title: str) -> str:
    ref: str = run(c.entity_router.create(type_="capture", title=title, body="x")).ref
    return ref


def test_a_deleted_number_is_not_minted_again(c: Components) -> None:
    first = _capture(c, "One")
    newest = _capture(c, "Two")
    run(c.entity_router.delete(ref=newest))
    again = _capture(c, "Three")
    assert again not in {first, newest}
    assert int(again.split("/")[1]) == int(newest.split("/")[1]) + 1


def test_the_retired_number_survives_a_restart(c: Components, tmp_path: Path) -> None:
    newest = _capture(c, "One")
    run(c.entity_router.delete(ref=newest))
    reopened = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")
    assert _capture(reopened, "Two") != newest
