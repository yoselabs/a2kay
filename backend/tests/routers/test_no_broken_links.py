"""A write never leaves a broken `[[link]]` (no-broken-links-on-write).

Three ways a link broke before, each accepted and only reported: a body that names nothing,
a rename of the entity a `[[Old Title]]` named, and a delete of an entity linked to.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client

from a2kay.core.typed_errors import ReferencedRequiredError, ValidationFailedError
from a2kay.mcp.server import fastmcp_server_from_components
from a2kay.wire.models import BodyEdit
from tests._helpers import as_list, decider, dig, maps, run
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter


def _entity(tmp_path: Path) -> EntityRouter:
    v = build_vault(tmp_path)
    entity = v.entity_router()
    run(entity.create(type_="project", id_="1", title="Alpha", body="Notes.\n"))
    return entity


def _version(entity: EntityRouter, ref: str) -> str:
    return run(entity.read(ref=ref, section="*")).meta.version


def _findings(caught: pytest.ExceptionInfo[ValidationFailedError]) -> list[dict[str, object]]:
    return maps(caught.value.details["findings"])


def _broken(entity: EntityRouter) -> list[str]:
    return [e.text for e in entity._graph.broken_refs()]


# --- a write may not add one ------------------------------------------------------------


def test_a_create_naming_nothing_is_refused_with_near_names(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    with pytest.raises(ValidationFailedError) as caught:
        run(entity.create(type_="project", id_="2", title="Beta", body="See [[Alpa]].\n"))

    (finding,) = _findings(caught)
    assert finding["check"] == "link_not_found"
    assert finding["text"] == "Alpa"
    # The refusal teaches the rule the first screen no longer states (ADR 0068): a body link binds now, a link field may wait.
    assert "a body link must name an entity that exists" in str(finding)
    assert "a link field may name one not yet created" in str(finding)
    assert [c["ref"] for c in maps(finding["candidates"])] == ["project/1"]
    with pytest.raises(Exception, match="not_found"):
        run(entity.read(ref="project/2"))


def test_links_that_bind_and_links_in_code_are_accepted(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    run(entity.create(type_="project", id_="2", title="Beta", body="[[Alpha]], [[project/1]], [[Beta]] and `[[Nothing]]`.\n"))

    assert _broken(entity) == []


def test_an_update_or_an_edit_adding_one_is_refused(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    run(entity.create(type_="project", id_="2", title="Beta", body="See [[Alpha]].\n"))

    with pytest.raises(ValidationFailedError):
        run(entity.update(ref="project/2", version=_version(entity, "project/2"), body="See [[Gamma]].\n"))
    with pytest.raises(ValidationFailedError):
        edit = BodyEdit(old_string="[[Alpha]]", new_string="[[Gamma]]")
        run(entity.update(ref="project/2", version=_version(entity, "project/2"), edits=[edit]))

    assert run(entity.read(ref="project/2")).body == "See [[Alpha]].\n"


def test_a_link_already_broken_does_not_block_other_writes(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = v.entity_router()
    run(entity.create(type_="project", id_="2", title="Beta", body="More.\n"))
    # a2kay refuses a write that adds one; a file edited outside it is where one comes from.
    (readme,) = (p for p in v.root.rglob("README.md") if "title: Beta" in p.read_text(encoding="utf-8"))
    readme.write_text(readme.read_text(encoding="utf-8") + "See [[Ghost]].\n", encoding="utf-8")
    v.reindex()
    assert _broken(entity) == ["Ghost"]

    run(entity.update(ref="project/2", version=_version(entity, "project/2"), fields={"status": "closed"}))
    edit = BodyEdit(old_string="More.", new_string="Even more.")
    run(entity.update(ref="project/2", version=_version(entity, "project/2"), edits=[edit]))


def test_a_name_several_entities_answer_to_is_refused(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    run(entity.create(type_="project", id_="3", title="Gamma", body="Notes.\n"))
    run(entity.create(type_="decision", fields=decider(entity), title="Zeta", parent="project/3", body="Notes.\n"))
    run(entity.create(type_="decision", fields=decider(entity), title="Zeta", parent="project/1", body="Notes.\n"))

    with pytest.raises(ValidationFailedError) as caught:
        run(entity.create(type_="project", id_="2", title="Beta", body="See [[Zeta]].\n"))

    (finding,) = _findings(caught)
    assert len(as_list(finding["candidates"])) == 2


def test_a_name_binds_in_the_writers_own_project_before_anywhere_else(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    run(entity.create(type_="project", id_="3", title="Gamma", body="Notes.\n"))
    run(entity.create(type_="decision", fields=decider(entity), title="Zeta", parent="project/3", body="Notes.\n"))
    mine = run(entity.create(type_="decision", fields=decider(entity), title="Zeta", parent="project/1", body="Notes.\n"))

    log = run(entity.create(type_="source", title="Gauge log", body="Notes.\n")).ref
    run(
        entity.create(
            type_="observation",
            title="Gauge reading",
            parent="project/1",
            fields={"date": "2026-10-01", "derived_from": [log]},
            body="Backs [[Zeta]].\n",
        )
    )

    (observation,) = [r for r in run(entity.read(ref=mine.ref)).links if r.dir == "in"]
    assert observation.edge == "mention"


def test_a_near_name_of_a_private_entity_is_offered_by_ref_and_title_but_a_restricted_one_is_not(tmp_path: Path) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config", sensitivity=True)
    run(c.entity_router.create(type_="project", id_="1", title="Secret Plan", fields={"sensitivity": "private"}, body="Notes.\n"))
    run(c.entity_router.create(type_="project", id_="2", title="Lab Results", fields={"sensitivity": "restricted"}, body="Notes.\n"))
    server = fastmcp_server_from_components(c)

    async def _go(name: str) -> object:
        async with Client(server) as client:
            args = {"type": "project", "title": "Beta", "body": f"[[{name}]]\n"}
            result = await client.call_tool("create", args, raise_on_error=False)
            return dig(result.structured_content or {}, "error", "details", "findings", 0, "candidates")

    assert asyncio.run(_go("Secret Plam")) == [{"ref": "project/1", "sensitivity": "private", "title": "Secret Plan"}]
    assert asyncio.run(_go("Lab Resalts")) == []


# --- a rename keeps the old name ----------------------------------------------------------


def test_a_rename_keeps_a_linked_old_title_as_an_alias(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    run(entity.create(type_="project", id_="2", title="Beta", body="See [[Alpha]].\n"))

    result = run(entity.update(ref="project/1", version=_version(entity, "project/1"), title="Gamma"))

    assert result.changed is True
    assert run(entity.read(ref="project/1", section="*")).fields.get("aliases") == ["Alpha"]
    assert _broken(entity) == []


# --- a delete names every link to it ------------------------------------------------------


def test_a_delete_of_a_linked_entity_is_refused_with_the_links(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    run(entity.create(type_="project", id_="2", title="Beta", body="See [[Alpha]].\n"))

    with pytest.raises(ReferencedRequiredError) as caught:
        run(entity.delete(ref="project/1"))

    assert caught.value.details["links"] == [{"ref": "project/2", "text": "Alpha", "via": "body"}]


def test_a_forced_delete_unlinks_the_links_it_leaves(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    run(entity.create(type_="project", id_="2", title="Beta", body="See [[Alpha]], `[[Alpha]]` and [[project/1|Alpha]].\n"))

    result = run(entity.delete(ref="project/1", force=True))

    assert result.dangling_referrers == ["project/2"]
    assert run(entity.read(ref="project/2")).body == "See Alpha, `[[Alpha]]` and Alpha.\n"
    assert _broken(entity) == []
