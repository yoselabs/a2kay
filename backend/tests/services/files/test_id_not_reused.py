"""A deleted entity's number is never minted again (ids-never-reused).

``mint_id`` was the graph's highest id + 1, so deleting the newest inbox item freed its number:
``inbox/386`` was created, deleted and created again, and git history showed two unrelated
entities under one ref.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import AppError
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _inbox(c: Components, title: str) -> str:
    ref: str = run(c.entity_router.create(type_="inbox", title=title, body="x")).ref
    return ref


def test_a_deleted_number_is_not_minted_again(c: Components) -> None:
    first = _inbox(c, "One")
    newest = _inbox(c, "Two")
    run(c.entity_router.delete(ref=newest))
    again = _inbox(c, "Three")
    assert again not in {first, newest}
    assert int(again.split("/")[1]) == int(newest.split("/")[1]) + 1


def test_the_retired_number_survives_a_restart(c: Components, tmp_path: Path) -> None:
    newest = _inbox(c, "One")
    run(c.entity_router.delete(ref=newest))
    reopened = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")
    assert _inbox(reopened, "Two") != newest


# --- a slug id is not reused either (a2kay-p0h0.86) ------------------------------------------


def _observation(c: Components, title: str, *, no_project: bool = False, id_: str | None = None) -> str:
    if not no_project:
        run(c.entity_router.create(type_="project", id_="1", title="P", body="Notes.\n"))
        run(c.entity_router.create(type_="source", title="Vendor log", body="x"))
    fields: dict[str, object] = {"date": "2026-10-01", "derived_from": ["Vendor log"]}
    ref: str = run(c.entity_router.create(type_="observation", title=title, parent="project/1", fields=fields, body="x", id_=id_)).ref
    return ref


def test_a_deleted_slug_is_not_given_to_the_next_entity_with_that_title(c: Components) -> None:
    first = _observation(c, "Vendor blog post")
    run(c.entity_router.delete(ref=first, force=True))
    second = _observation(c, "Vendor blog post", no_project=True)
    assert second != first
    assert second.startswith(first)


def test_an_explicit_id_that_was_deleted_is_refused(c: Components) -> None:
    first = _observation(c, "Vendor blog post")
    run(c.entity_router.delete(ref=first, force=True))
    with pytest.raises(AppError) as err:
        _observation(c, "Something else", no_project=True, id_=first.split("/")[1])
    assert "deleted entity" in str(err.value)


# --- a number whose file exists is not minted (a2kay-ptj9.4) ----------------------------------


def test_a_number_held_by_a_file_of_another_kind_is_skipped(tmp_path: Path) -> None:
    """``Tasks/0001-x.md`` typed ``list_item`` is ``list_item/1``, so the graph holds no task 1; the file still holds the number."""
    vault = tmp_path / "vault"
    c = init_and_build("kay-demo", vault_root=vault, config_root=tmp_path / "config", plugin="kernel")
    (vault / "Tasks").mkdir(exist_ok=True)
    (vault / "Tasks" / "0001-draft-x.md").write_text("---\ntype: list_item\ntitle: Draft x\nstatus: open\n---\n- [ ] Draft x\n")
    c = init_and_build("kay-demo", vault_root=vault, config_root=tmp_path / "config", plugin="kernel")
    fields: dict[str, object] = {"firmness": "firm", "status": "proposed", "trust": "low"}
    first = run(c.entity_router.create(type_="task", title="New thing", fields=fields, body="x")).ref
    second = run(c.entity_router.create(type_="task", title="Another thing", fields=fields, body="x")).ref
    assert (first, second) == ("task/2", "task/3")
    assert run(c.entity_router.read(ref="list_item/1")).title == "Draft x"
