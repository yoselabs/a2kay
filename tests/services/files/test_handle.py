"""A handle is the number people use for a kind under its parent: ``ADR 0007``, never an id (ADR 0050)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.typed_errors import ServerOwnedKeyError
from a2kay.core.uri import parse_anchor
from tests._helpers import decider, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter
    from tests.conftest import Vault


def _routers(tmp_path: Path) -> tuple[EntityRouter, Vault]:
    v = build_vault(tmp_path)
    entity = v.entity_router()
    run(entity.create(type_="project", id_="85", title="Acme", body="Notes.\n"))
    run(entity.create(type_="project", id_="90", title="Zephyr", body="Notes.\n"))
    return entity, v


def _decide(entity: EntityRouter, parent: str, title: str) -> str:
    return run(entity.create(type_="decision", parent=f"project/{parent}", title=title, fields=decider(entity), body="Notes.\n")).ref


def _handle(entity: EntityRouter, ref: str) -> int:
    label = run(entity.read(ref=ref)).handle
    assert label is not None
    return int(label.removeprefix("ADR "))


def _path(entity: EntityRouter, ref: str) -> str:
    return entity._store.locate(parse_anchor(ref))


def test_handles_restart_in_each_project_while_ids_stay_one_number_per_kind(tmp_path: Path) -> None:
    entity, _ = _routers(tmp_path)
    a, b, c = _decide(entity, "85", "a"), _decide(entity, "85", "b"), _decide(entity, "90", "c")
    assert [a, b, c] == ["decision/1", "decision/2", "decision/3"]
    assert [_handle(entity, r) for r in (a, b, c)] == [1, 2, 1]
    assert _path(entity, c) == "Projects/090-zephyr/decisions/0003-c.md"


def test_a_handle_is_never_written_by_a_caller(tmp_path: Path) -> None:
    entity, _ = _routers(tmp_path)
    with pytest.raises(ServerOwnedKeyError):
        run(entity.create(type_="decision", parent="project/85", title="x", fields={**decider(entity), "handle": 7}, body="Notes.\n"))
    ref = _decide(entity, "85", "a")
    version = run(entity.read(ref=ref)).meta.version
    with pytest.raises(ServerOwnedKeyError):
        run(entity.update(ref=ref, version=version, fields={"handle": 9}))


def test_a_move_keeps_the_id_and_mints_a_handle_in_the_new_project(tmp_path: Path) -> None:
    entity, _ = _routers(tmp_path)
    _decide(entity, "85", "first")
    moving = _decide(entity, "85", "x")
    _decide(entity, "90", "y")
    version = run(entity.read(ref=moving)).meta.version
    moved = run(entity.update(ref=moving, version=version, parent="project/90"))
    assert moved.ref == moving
    assert _handle(entity, moving) == 2
    assert _path(entity, moving) == "Projects/090-zephyr/decisions/0002-x.md"


@pytest.mark.parametrize(
    ("handle", "reason"),
    [
        pytest.param({"format": "ADR", "scope": "parent"}, "no {n}", id="a_format_without_a_slot"),
        pytest.param({"format": "ADR {n}", "scope": "vault"}, "scope", id="only_parent_scope"),
        pytest.param({"scope": "parent"}, "format", id="a_format_is_required"),
    ],
)
def test_a_malformed_handle_is_refused(handle: dict[str, Any], reason: str) -> None:
    reasons = validate_type_definition(
        {
            "name": "ledger",
            "id": {"type": "number"},
            "handle": handle,
            "parents": ["project"],
            "file_pattern": "{parent_path}/ledger/{id:04}.md",
            "shape": "leaf",
            "when_to_use": "A ledger row.",
        }
    )
    assert any(reason in r for r in reasons)


def test_a_handle_needs_a_parent_to_number_under() -> None:
    reasons = validate_type_definition(
        {
            "name": "ledger",
            "id": {"type": "number"},
            "handle": {"format": "L{n}", "scope": "parent"},
            "file_pattern": "Ledger/{id:04}.md",
            "shape": "leaf",
            "when_to_use": "A flat ledger row.",
        }
    )
    assert any("no `parents`" in r for r in reasons)


def test_n_is_no_placeholder_of_a_file_pattern() -> None:
    reasons = validate_type_definition(
        {"name": "ledger", "id": {"type": "slug"}, "file_pattern": "Ledger/{n:04}-{slug}.md", "shape": "leaf", "when_to_use": "A row."}
    )
    assert any("ordinal_placeholder" in r for r in reasons)
