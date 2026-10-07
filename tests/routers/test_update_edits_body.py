"""`update(edits=…)` changes the body by exact text, and a body write needs the whole body read
(update-edits-body).

A plain read of a long body is its lead and an outline; `update(body=…)` replaces the body whole.
An agent that edited what it was shown and sent it back deleted every part it was not shown.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest
from fastmcp import Client

from a2kay.core.body_edits import apply_edits
from a2kay.core.typed_errors import InvalidArgumentError, VersionConflictError
from a2kay.mcp.server import fastmcp_server_from_components
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from a2kay.wire.models import BodyEdit
from tests._helpers import run
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

#: Twenty sections of about 1 KB each: over the 12 KB read budget, so a plain read is cut.
_LONG = "".join(f"## Part {i}\n\n" + f"Paragraph {i}. " * 80 + "\n\n" for i in range(20))


def _entity(tmp_path: Path, body: str = "Alpha.\n\nBeta.\n") -> EntityRouter:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    run(entity.create(type_="project", id_="1", title="Acme", body=body))
    return entity


def _body(entity: EntityRouter) -> str:
    return run(entity.read(ref="project/1", section="*")).body or ""


def _version(entity: EntityRouter, section: str | None = None) -> str:
    return run(entity.read(ref="project/1", section=section)).meta.version


def _edit(old: str, new: str, *, replace_all: bool = False) -> BodyEdit:
    return BodyEdit(old_string=old, new_string=new, replace_all=replace_all)


# --- edits ---------------------------------------------------------------------------


def test_one_edit_changes_one_passage(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    result = run(entity.update(ref="project/1", version=_version(entity), edits=[_edit("Beta.", "Gamma.")]))

    assert result.changed is True
    assert _body(entity) == "Alpha.\n\nGamma.\n"


def test_replace_all_replaces_every_match() -> None:
    assert apply_edits("a TODO b TODO", [("TODO", "done", True)]) == "a done b done"


def test_edits_apply_in_order() -> None:
    assert apply_edits("one", [("one", "two", False), ("two", "three", False)]) == "three"


@pytest.mark.parametrize(("body", "found"), [("no match here", 0), ("TODO and TODO", 2)])
def test_a_miss_or_a_double_match_is_refused(body: str, found: int) -> None:
    with pytest.raises(InvalidArgumentError) as caught:
        apply_edits(body, [("TODO", "done", False)])
    assert caught.value.details == {"argument": "edits", "index": 0, "found": found}


def test_a_failed_later_edit_writes_nothing(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    with pytest.raises(InvalidArgumentError) as caught:
        run(entity.update(ref="project/1", version=_version(entity), edits=[_edit("Beta.", "Gamma."), _edit("Delta.", "x")]))

    assert caught.value.details["index"] == 1
    assert _body(entity) == "Alpha.\n\nBeta.\n"


@pytest.mark.parametrize("edits", [[], [BodyEdit(old_string="", new_string="x")]])
def test_no_edits_or_an_empty_old_string_is_refused(tmp_path: Path, edits: list[BodyEdit]) -> None:
    entity = _entity(tmp_path)
    with pytest.raises(InvalidArgumentError):
        run(entity.update(ref="project/1", version=_version(entity), edits=edits))


def test_edits_with_a_body_is_refused(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    with pytest.raises(InvalidArgumentError) as caught:
        run(entity.update(ref="project/1", version=_version(entity), body="New.\n", edits=[_edit("Beta.", "x")]))
    assert caught.value.details["argument"] == "edits"


def test_a_stale_version_is_a_conflict_before_any_edit(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    with pytest.raises(VersionConflictError):
        run(entity.update(ref="project/1", version="0" * 64, edits=[_edit("Nowhere.", "x")]))


# --- a body write needs the whole body read --------------------------------------------


def test_a_read_that_shows_the_whole_body_has_a_bare_version(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    assert not _version(entity).endswith("~part")
    long = _entity(tmp_path / "long", _LONG)
    assert not _version(long, "*").endswith("~part")


def test_a_cut_read_and_a_section_read_are_marked(tmp_path: Path) -> None:
    entity = _entity(tmp_path, _LONG)
    plain = run(entity.read(ref="project/1"))
    assert plain.meta.truncated is True
    assert plain.meta.version.endswith("~part")
    section = (plain.outline or [])[1].id
    assert _version(entity, section).endswith("~part")


def test_a_body_sent_back_after_a_cut_read_is_refused(tmp_path: Path) -> None:
    entity = _entity(tmp_path, _LONG)
    plain = run(entity.read(ref="project/1"))

    for force in (False, True):
        with pytest.raises(InvalidArgumentError) as caught:
            run(entity.update(ref="project/1", version=plain.meta.version, body=plain.body, force=force))
        assert caught.value.details == {"argument": "body", "reason": "partial_read"}

    assert _body(entity) == _LONG


def test_a_whole_read_allows_a_body_write(tmp_path: Path) -> None:
    entity = _entity(tmp_path, _LONG)

    run(entity.update(ref="project/1", version=_version(entity, "*"), body="Short now.\n"))

    assert _body(entity) == "Short now.\n"


def test_edits_after_a_cut_read_succeed_and_stay_marked(tmp_path: Path) -> None:
    entity = _entity(tmp_path, _LONG)
    version = _version(entity)

    result = run(entity.update(ref="project/1", version=version, edits=[_edit("## Part 19", "## Last part")]))

    assert result.version.endswith("~part")
    assert _body(entity) == _LONG.replace("## Part 19", "## Last part")


def test_a_chained_write_cannot_launder_a_partial_version(tmp_path: Path) -> None:
    entity = _entity(tmp_path, _LONG)

    first = run(entity.update(ref="project/1", version=_version(entity), fields={"status": "closed"}))

    assert first.version.endswith("~part")
    with pytest.raises(InvalidArgumentError):
        run(entity.update(ref="project/1", version=first.version, body="Lost the rest.\n"))


def test_delete_accepts_a_partial_version(tmp_path: Path) -> None:
    entity = _entity(tmp_path, _LONG)
    run(entity.delete(ref="project/1", version=_version(entity)))


def test_the_update_description_teaches_both_rules() -> None:
    doc = EntityRouter.update.__doc__ or ""
    assert "edits" in doc
    assert "old_string" in doc
    assert "~part" in doc


def test_edits_over_the_mcp_wire(tmp_path: Path) -> None:
    server = fastmcp_server_from_components(init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config"))

    async def _go() -> Any:
        async with Client(server) as client:
            await client.call_tool("create", {"type": "project", "id": "1", "title": "Acme", "body": _LONG})
            read: Any = (await client.call_tool("read", {"ref": "project/1"})).structured_content
            edit = {"old_string": "Paragraph 19.", "new_string": "Done.", "replace_all": True}
            await client.call_tool("update", {"ref": "project/1", "version": read["meta"]["version"], "edits": [edit]})
            star: Any = (await client.call_tool("read", {"ref": "project/1", "section": "*"})).structured_content
            return star["body"]

    assert asyncio.run(_go()) == _LONG.replace("Paragraph 19.", "Done.")
