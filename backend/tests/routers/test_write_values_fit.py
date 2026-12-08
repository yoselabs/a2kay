"""A value a write sends fits its field (write-values-fit-their-field).

The 2026-10-06 cold-agent review wrote an int into a ``datetime`` field, a scalar into a
``list[link]`` field and a misspelled-kind ref into a link field, and every write was taken.
Each test maps to a scenario of the change's specs; the first three replay the reviewer's
calls over the real MCP server.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from fastmcp.client.client import CallToolResult

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.typed_errors import ValidationFailedError
from a2kay.mcp.server import fastmcp_server_from_components
from a2kay.wire.models import KindField
from tests._helpers import as_map, as_str, decider, dig, maps, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.wire.models import CreateResult, WriteResult

_TIME_FORMS = "YYYY, YYYY-MM, YYYY-MM-DD or an ISO instant"


class World:
    """A vault with an inbox item, a decision 188 under a project, and a kind of every type."""

    def __init__(self, tmp_path: Path) -> None:
        self.c: Components = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
        self.c.ontology.upsert(
            EntityType(
                id=IdSpec(type="slug"),
                name="gadget",
                file_pattern="Gadgets/{slug}.md",
                shape="leaf",
                when_to_use="A thing with a field of every type.",
                fields=(
                    FieldSpec(name="title", required=True),
                    FieldSpec(name="count", type="int"),
                    FieldSpec(name="price", type="float"),
                    FieldSpec(name="active", type="bool"),
                    FieldSpec(name="label"),
                    FieldSpec(name="born", type="datetime"),
                    FieldSpec(name="labels", type="list[string]"),
                    FieldSpec(name="owner", type="link[person]"),
                ),
            )
        )
        run(self.c.entity_router.create(type_="project", id_="7", title="Acme Rollout", body="Notes.\n"))
        run(
            self.c.entity_router.create(
                type_="decision",
                fields=decider(self.c.entity_router),
                id_="188",
                title="Ship the pilot",
                parent="project/7",
                body="We ship.",
            )
        )
        run(self.c.entity_router.create(type_="inbox", id_="1", title="Call Robin about the pilot"))
        self.vault = self.c.layout.vault_root

    def version(self, ref: str) -> str:
        return run(self.c.entity_router.read(ref=ref)).meta.version

    def update(self, ref: str, **fields: object) -> WriteResult:
        return run(self.c.entity_router.update(ref=ref, version=self.version(ref), fields=fields))

    def add(self, ref: str, **members: object) -> WriteResult:
        return run(self.c.entity_router.update(ref=ref, version=self.version(ref), add=members))

    def gadget(self, **fields: object) -> CreateResult:
        return run(self.c.entity_router.create(type_="gadget", title="Widget", fields=fields))

    def inbox_text(self) -> str:
        (path,) = (self.vault / "Inbox").glob("1-*.md")
        return path.read_text(encoding="utf-8")

    def hand_edit(self, lines: str) -> None:
        """The owner adds frontmatter lines to the inbox item by hand; the watcher indexes it."""
        (path,) = (self.vault / "Inbox").glob("1-*.md")
        path.write_text(path.read_text(encoding="utf-8").replace("---\n", f"---\n{lines}", 1), encoding="utf-8")
        run(self.c.admin_router.reconcile())

    def refused(self, ref: str, *, via: str = "fields", **fields: object) -> list[dict[str, object]]:
        before = self.inbox_text() if ref == "inbox/1" else None
        with pytest.raises(ValidationFailedError) as caught:
            (self.add if via == "add" else self.update)(ref, **fields)
        if before is not None:
            assert self.inbox_text() == before, "a refused write leaves the file as it was"
        return maps(caught.value.details["findings"])

    def mcp(self, tool: str, args: dict[str, object]) -> CallToolResult:
        server = fastmcp_server_from_components(self.c)

        async def go() -> CallToolResult:
            async with Client(server) as client:
                result = await client.call_tool(tool, args, raise_on_error=False)
                assert isinstance(result, CallToolResult)
                return result

        return asyncio.run(go())


@pytest.fixture
def w(tmp_path: Path) -> World:
    return World(tmp_path)


def _error(res: CallToolResult) -> dict[str, object]:
    return as_map(dig(res.structured_content, "error"))


def _only(findings: list[dict[str, object]], check: str) -> dict[str, object]:
    (finding,) = [f for f in findings if f["check"] == check]
    return finding


# --- the reviewer's three calls, over MCP -------------------------------------------


def test_an_int_for_a_datetime_field_is_refused_over_mcp(w: World) -> None:
    before = w.inbox_text()
    res = w.mcp("update", {"ref": "inbox/1", "version": w.version("inbox/1"), "fields": {"arrived_at": 12345}})

    assert res.is_error
    error = _error(res)
    assert error["code"] == "validation_failed"
    finding = _only(maps(dig(error, "details", "findings")), "wrong_type")
    assert finding["field"] == "arrived_at"
    assert _TIME_FORMS in as_str(finding["expected"])
    # Lean (a2kay-6x01.6): the one field's spec rides on the finding; the kind is named, never echoed whole.
    assert finding["spec"] == {"name": "arrived_at", "type": "datetime"}
    assert KindField.model_validate(finding["spec"]).required is False
    assert (dig(error, "details", "kind"), dig(error, "details", "contract")) == ("inbox", 'intro(kinds=["inbox"], purpose="write")')
    assert w.inbox_text() == before


def test_a_scalar_for_a_list_of_links_is_refused_over_mcp(w: World) -> None:
    res = w.mcp("create", {"type": "inbox", "title": "Second", "fields": {"about": "not-a-list"}})

    assert res.is_error
    finding = _only(maps(dig(_error(res), "details", "findings")), "wrong_type")
    assert finding["field"] == "about"
    assert "list" in as_str(finding["expected"])


def test_a_misspelled_kind_is_refused_with_what_it_meant_over_mcp(w: World) -> None:
    res = w.mcp("update", {"ref": "inbox/1", "version": w.version("inbox/1"), "fields": {"absorbed_into": "decisin/188"}})

    assert res.is_error
    error = _error(res)
    assert error["code"] == "validation_failed"
    finding = _only(maps(dig(error, "details", "findings")), "link_not_found")
    assert finding["field"] == "absorbed_into"
    assert finding["text"] == "decisin/188"
    assert "decision" in as_str(finding["reason"])
    assert [c["ref"] for c in maps(finding["candidates"])] == ["decision/188"]


# --- validation-service: a value a write sends fits its field's declared type --------


@pytest.mark.parametrize("when", ["2026", "2026-07", "2026-07-09", "2026-07-09T10:00:00Z"])
def test_partial_dates_are_accepted(w: World, when: str) -> None:
    assert w.update("inbox/1", arrived_at=when).changed


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("count", "5", "an integer"),
        ("count", True, "an integer"),
        ("price", "2.5", "a number"),
        ("price", True, "a number"),
        ("active", "yes", "true or false"),
        ("label", 7, "text"),
        ("born", "next tuesday", _TIME_FORMS),
        ("labels", "solo", "a list of text"),
        ("labels", ["ok", 3], "text"),
    ],
)
def test_a_value_is_held_to_its_declared_type(w: World, field: str, value: object, expected: str) -> None:
    with pytest.raises(ValidationFailedError) as caught:
        w.gadget(**{field: value})
    finding = _only(maps(caught.value.details["findings"]), "wrong_type")
    assert finding["field"] == field
    assert expected in as_str(finding["expected"])
    assert not (w.vault / "Gadgets").exists() or not list((w.vault / "Gadgets").iterdir())


def test_well_typed_values_are_written(w: World) -> None:
    made = w.gadget(count=3, price=2.5, active=False, label="blue", born="2026-07", labels=["a", "b"])
    assert made.changed


def test_two_wrong_values_come_back_together(w: World) -> None:
    with pytest.raises(ValidationFailedError) as caught:
        w.gadget(born="banana", label=7)
    assert {(f["check"], f["field"]) for f in maps(caught.value.details["findings"])} == {("wrong_type", "born"), ("wrong_type", "label")}


def test_a_files_old_value_does_not_block_an_unrelated_update(w: World) -> None:
    w.hand_edit("sha256: 12345\n")

    assert w.update("inbox/1", status="parked").changed
    assert "sha256: 12345" in w.inbox_text()


# --- id-links: a link field value resolves when it is written ------------------------


def test_an_explicit_ref_to_an_entity_not_created_yet_waits_and_names_the_nearest(w: World) -> None:
    """a2kay-6x01.11: a forward link is the documented flow; the warning carries what it may have meant."""
    written = w.update("inbox/1", absorbed_into="decision/1888")
    (warning,) = [x for x in written.warnings if x.startswith("unbound_link: absorbed_into")]
    assert "not created yet" in warning
    assert "decision/188" in warning


def test_a_ref_whose_id_no_entity_of_its_kind_can_have_is_refused(w: World) -> None:
    finding = _only(w.refused("inbox/1", via="add", about=["[[project/Ghost|Ghost]]"]), "link_not_found")
    assert "can never name an entity" in as_str(finding["reason"])


def test_a_name_matching_nothing_is_stored_as_plain_text_and_reported(w: World) -> None:
    written = w.add("inbox/1", about=["Fabrikam board"])

    assert any(x.startswith("unbound_link:") and "about" in x and "Fabrikam board" in x for x in written.warnings)
    text = w.inbox_text()
    assert "Fabrikam board" in text
    assert "[[Fabrikam board]]" not in text
    edges = [(e.text, e.origin, e.target_uri) for e in w.c.graph.outgoing("kay://entity/inbox/1") if e.edge_type == "about"]
    assert edges == [("Fabrikam board", "frontmatter_ref", None)]
    assert w.c.graph.broken_refs() == []


def test_a_unique_name_binds(w: World) -> None:
    w.update("inbox/1", absorbed_into="Ship the pilot")
    assert "[[decision/188|Ship the pilot]]" in w.inbox_text()


def test_a_value_already_held_is_kept_as_stored(w: World) -> None:
    w.hand_edit("about:\n  - Sam Okoro\n  - '[[project/99]]'\n")
    written = w.add("inbox/1", about=["project/7"])

    assert written.changed
    text = w.inbox_text()
    assert "- Sam Okoro" in text
    assert "[[project/99]]" in text
    assert "[[project/7|Acme Rollout]]" in text
