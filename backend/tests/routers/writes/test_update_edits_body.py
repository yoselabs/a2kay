"""`update(edits=…)` changes the body by exact text, and a body write needs the whole body read
(update-edits-body).

A plain read of a long body is its lead and an outline; `update(body=…)` replaces the body whole.
An agent that edited what it was shown and sent it back deleted every part it was not shown.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client

from a2kay.core.typed_errors import InvalidArgumentError, VersionConflictError
from a2kay.core.writes.body_edits import apply_edits
from a2kay.mcp.server import fastmcp_server_from_components
from a2kay.routers.entity import EntityRouter
from a2kay.wire.models import BodyEdit
from tests._helpers import as_str, dig, run, structured
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

#: Twenty sections of about 1 KB each: over the 12 KB read budget, so a plain read is cut.
_LONG = "".join(f"## Part {i}\n\n" + f"Paragraph {i}. " * 80 + "\n\n" for i in range(20))


def _entity(tmp_path: Path, body: str = "Alpha.\n\nBeta.\n") -> EntityRouter:
    v = build_vault(tmp_path)
    entity = v.entity_router()
    run(entity.create(type_="project", id_="1", title="Acme", body=body))
    return entity


def _body(entity: EntityRouter) -> str:
    return run(entity.read(ref="project/1", section="*")).body or ""


def _version(entity: EntityRouter, section: str | None = None) -> str:
    return run(entity.read(ref="project/1", section=section)).meta.version


def _edit(old: str, new: str, *, replace_all: bool = False) -> BodyEdit:
    return BodyEdit(old_string=old, new_string=new, replace_all=replace_all)


# --- edits ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "edits", "expected"),
    [
        pytest.param("a TODO b TODO", [("TODO", "done", True)], "a done b done", id="replace_all_replaces_every_match"),
        pytest.param("one", [("one", "two", False), ("two", "three", False)], "three", id="edits_apply_in_order"),
    ],
)
def test_apply_edits(body: str, edits: list[tuple[str, str, bool]], expected: str) -> None:
    assert apply_edits(body, edits) == expected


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

    async def _go() -> object:
        async with Client(server) as client:
            await client.call_tool("create", {"type": "project", "id": "1", "title": "Acme", "body": _LONG})
            read = structured(await client.call_tool("read", {"ref": "project/1"}))
            edit = {"old_string": "Paragraph 19.", "new_string": "Done.", "replace_all": True}
            await client.call_tool("update", {"ref": "project/1", "version": dig(read, "meta", "version"), "edits": [edit]})
            star = structured(await client.call_tool("read", {"ref": "project/1", "section": "*"}))
            return star["body"]

    assert asyncio.run(_go()) == _LONG.replace("Paragraph 19.", "Done.")


@pytest.mark.parametrize("body", ["Alpha.\n\nBeta.\n", _LONG], ids=["short", "long"])
def test_the_version_an_outline_read_hands_out_is_good_for_edits(tmp_path: Path, body: str) -> None:
    entity = _entity(tmp_path, body)
    outline = run(entity.read(ref="project/1", outline=True))
    assert outline.meta.version.endswith("~part")
    old = "Beta." if body.startswith("Alpha") else "## Part 19"

    result = run(entity.update(ref="project/1", version=outline.meta.version, edits=[_edit(old, "Gamma.")]))

    assert "Gamma." in _body(entity)
    assert result.version.endswith("~part")


def test_a_stale_part_token_says_so_and_the_current_version_works_for_edits(tmp_path: Path) -> None:
    entity = _entity(tmp_path, _LONG)
    stale = run(entity.read(ref="project/1", outline=True)).meta.version
    run(entity.update(ref="project/1", version=_version(entity), fields={"status": "closed"}))

    with pytest.raises(VersionConflictError) as caught:
        run(entity.update(ref="project/1", version=stale, edits=[_edit("## Part 19", "## Last part")]))

    assert "stale" in as_str(caught.value.details["note"])
    current = as_str(dig(caught.value.details, "current", "meta", "version"))
    run(entity.update(ref="project/1", version=current, edits=[_edit("## Part 19", "## Last part")]))
    assert "## Last part" in _body(entity)
