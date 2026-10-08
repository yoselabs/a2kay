"""A deleted entity's number is never minted again (ids-never-reused).

``mint_id`` was the graph's highest id + 1, so deleting the newest capture freed its number:
``capture/386`` was created, deleted and created again, and git history showed two unrelated
entities under one ref.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import AppError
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


# --- a slug id is not reused either (a2kay-p0h0.86) ------------------------------------------


def _signal(c: Components, title: str, **kw: Any) -> str:
    run(c.entity_router.create(type_="project", id_="1", title="P")) if not kw.pop("no_project", False) else None
    ref: str = run(
        c.entity_router.create(type_="signal", title=title, parent="project/1", fields={"date": "2026-10-01"}, body="x", **kw)
    ).ref
    return ref


def test_a_deleted_slug_is_not_given_to_the_next_entity_with_that_title(c: Components) -> None:
    first = _signal(c, "Vendor blog post")
    run(c.entity_router.delete(ref=first, force=True))
    second = _signal(c, "Vendor blog post", no_project=True)
    assert second != first
    assert second.startswith(first)


def test_an_explicit_id_that_was_deleted_is_refused(c: Components) -> None:
    first = _signal(c, "Vendor blog post")
    run(c.entity_router.delete(ref=first, force=True))
    with pytest.raises(AppError) as err:
        _signal(c, "Something else", no_project=True, id_=first.split("/")[1])
    assert "deleted entity" in str(err.value)
