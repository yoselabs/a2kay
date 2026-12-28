"""Deny by default on every agent surface, and the opt-in (entity-sensitivity).

Each test reads through the in-memory fastmcp ``Client``: an MCP principal, which sees
normal content unless it opts in. The vault is in ``_rig``.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

import pytest
import verbs
from verbs.testing_degradation import Outcome, Surface

from a2kay.core.calls.call_context import Call, entered
from a2kay.core.sensitivity import FULL, NORMAL, PRIVATE
from tests._helpers import as_map, as_str, decider, dig, maps
from tests.sensitivity._rig import build

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from fastmcp.tools import ToolResult

    from tests.sensitivity._rig import Rig


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return build(tmp_path)


def _refs(rows: Sequence[Mapping[str, object]]) -> set[str]:
    return {as_str(r["ref"]) for r in rows}


# --- derivation --------------------------------------------------------------------


def test_a_child_inherits_its_container_and_a_link_does_not(rig: Rig) -> None:
    g = rig.c.graph
    level = {ref: g.get_node(f"kay://entity/{ref}").sensitivity for ref in rig.refs.values()}  # type: ignore[union-attr]
    assert level[rig.refs["restricted_child"]] == "restricted"
    assert level[rig.refs["restricted_register"]] == "restricted"
    assert level[rig.refs["private_child"]] == "private"
    # The decision links the restricted source; links never carry a level.
    assert level[rig.refs["decision"]] is None
    assert level[rig.refs["note"]] is None


def test_re_marking_a_container_re_derives_its_subtree(rig: Rig) -> None:
    e = rig.c.entity_router
    normal = rig.refs["normal"]
    current = asyncio.run(e.read(ref=normal))
    asyncio.run(e.update(ref=normal, version=current.meta.version, fields={"sensitivity": "private"}))
    node = rig.c.graph.get_node(f"kay://entity/{rig.refs['decision']}")
    assert node is not None
    assert node.sensitivity == "private"
    reply = rig.call("find", {"type": "decision"})
    assert rig.refs["decision"] not in _refs(reply.rows("items"))


def test_moving_out_of_a_private_container_lowers_the_level(rig: Rig) -> None:
    e = rig.c.entity_router
    child = rig.refs["private_child"]
    current = asyncio.run(e.read(ref=child))
    asyncio.run(e.update(ref=child, version=current.meta.version, parent=rig.refs["normal"]))
    node = rig.c.graph.get_node(f"kay://entity/{child}")
    assert node is not None
    assert node.sensitivity is None


# --- find --------------------------------------------------------------------------


def test_listing_registers_leaves_the_restricted_ones_out(rig: Rig) -> None:
    reply = rig.call("find", {"type": "list"})
    assert not reply.error, reply.raw
    assert _refs(reply.rows("items")) == {rig.refs["normal_register"]}
    assert "withheld" not in reply.data  # restricted is never counted
    assert "total" not in reply.data  # one row beside a count of one


def test_a_private_match_is_counted_not_shown(rig: Rig) -> None:
    reply = rig.call("find", {"type": "decision"})
    shown = _refs(reply.rows("items"))
    assert rig.refs["private_child"] not in shown
    assert rig.refs["restricted_child"] not in shown
    assert reply.data["withheld"] == 1


def test_naming_a_withheld_parent_is_refused(rig: Rig) -> None:
    assert rig.call("find", {"parent": rig.refs["restricted"]}).code == "restricted"
    assert rig.call("find", {"parent": rig.refs["private"]}).code == "private_withheld"
    assert rig.call("find", {"backlinks_of": rig.refs["source"]}).code == "restricted"


def test_find_rows_name_no_withheld_neighbour_and_count_no_withheld_child(rig: Rig) -> None:
    reply = rig.call("find", {"type": "project"})
    assert _refs(reply.rows("items")) == {rig.refs["normal"]}
    assert reply.data["withheld"] == 1
    assert reply.leaked() == []


def test_text_search_never_ranks_a_withheld_entity(rig: Rig) -> None:
    reply = rig.call("find", {"text": "decided"})
    shown = _refs(reply.rows("items"))
    assert rig.refs["restricted_child"] not in shown
    assert rig.refs["private_child"] not in shown
    assert reply.data.get("withheld") == 1  # the private decision; the restricted one is not counted
    assert reply.leaked() == []


def test_sensitive_chunks_do_not_crowd_out_normal_hits(tmp_path: Path) -> None:
    rig = build(tmp_path)
    e = rig.c.entity_router
    for n in range(40):
        asyncio.run(
            e.create(
                type_="decision",
                fields=decider(e),
                title=f"Zephyr row {n}",
                parent=rig.refs["restricted"],
                body="zephyr zephyr zephyr zephyr\n",
            )
        )
    for n in range(3):
        asyncio.run(e.create(type_="decision", fields=decider(e), title=f"Plain {n}", parent=rig.refs["normal"], body="one zephyr here\n"))
    reply = rig.call("find", {"text": "zephyr", "limit": 5})
    titles = {r.get("title") for r in reply.rows("items")}
    assert titles == {"Plain 0", "Plain 1", "Plain 2"}


# --- read --------------------------------------------------------------------------


def test_reading_a_restricted_ref_refuses_with_a_hint(rig: Rig) -> None:
    reply = rig.call("read", {"ref": rig.refs["restricted_child"]})
    assert reply.code == "restricted"
    assert "sensitive" in as_str(reply.at("error", "hint"))
    assert reply.leaked() == []
    assert rig.call("read", {"ref": rig.refs["private"]}).code == "private_withheld"


def test_a_link_to_a_withheld_entity_is_a_stub_and_its_body_text_is_masked(rig: Rig) -> None:
    reply = rig.call("read", {"ref": rig.refs["note"]})
    assert not reply.error, reply.raw
    links = {row["ref"]: row for row in reply.rows("links")}
    stub = links[rig.refs["restricted"]]
    assert stub["sensitivity"] == "restricted"
    assert "title" not in stub
    assert links[rig.refs["private"]]["sensitivity"] == "private"
    assert links[rig.refs["normal"]]["title"] == "Acme Rollout"
    body = as_str(reply.data["body"])
    assert f"[[{rig.refs['restricted']}]]" in body
    assert f"[[{rig.refs['normal']}|Acme]]" in body
    assert reply.leaked() == []


def test_ancestors_of_a_visible_child_of_nothing_withheld_keep_their_titles(rig: Rig) -> None:
    reply = rig.call("read", {"ref": rig.refs["decision"]})
    assert reply.data["ancestors"] == [{"ref": rig.refs["normal"], "title": "Acme Rollout", "children": 2}]
    # The decision links the restricted source: a stub, no title.
    (src,) = [row for row in reply.rows("links") if row["ref"] == rig.refs["source"]]
    # Its wikilink text is the ref and a label, which the body holds: the row leaves it out (a2kay-6cwt.21).
    assert src == {"ref": rig.refs["source"], "edge": "mention", "dir": "out", "sensitivity": "restricted"}
    assert reply.leaked() == []


def test_a_sensitive_field_is_withheld_from_a_visible_entity(rig: Rig) -> None:
    reply = rig.call("read", {"ref": rig.refs["person"]})
    assert "relationship" not in as_map(reply.data.get("fields", {}))
    assert reply.data["withheld_fields"] == ["relationship"]
    assert reply.leaked() == []
    opted = rig.call("read", {"ref": rig.refs["person"], "sensitive": {"level": "private", "reason": "the user asked"}})
    assert opted.at("fields", "relationship") == {"status": "CANARY-FIELD"}


def test_a_version_conflict_on_a_restricted_entity_carries_no_content(rig: Rig) -> None:
    reply = rig.call("update", {"ref": rig.refs["restricted_child"], "version": "stale", "body": "x"})
    assert reply.code == "version_conflict"
    assert reply.leaked() == []


# --- intro and resources -------------------------------------------------------------


def test_intro_leaves_the_sensitive_set_out(rig: Rig) -> None:
    reply = rig.call("intro", {"view": "stats"})
    assert not reply.error
    assert reply.leaked() == []
    blob = json.dumps(reply.data)
    for key in ("restricted", "restricted_child", "private", "private_child", "source"):
        assert rig.refs[key] not in blob
    assert reply.at("stats", "sensitive") == {"private": 2, "restricted": 4}


def test_resources_leave_the_sensitive_set_out(rig: Rig) -> None:
    for uri in ("kay://entity", "kay://entity/project", "kay://entity/decision", "kay://intro"):
        text = rig.resource(uri)
        assert not [c for c in ("CANARY",) if c in text], uri
        assert rig.refs["restricted"] not in text.split("|")[0] or uri == "kay://entity"
    refused = rig.resource(f"kay://entity/{rig.refs['restricted']}")
    assert "CANARY" not in refused
    person = rig.resource(f"kay://entity/{rig.refs['person']}")
    assert "CANARY" not in person


# --- the opt-in ----------------------------------------------------------------------


def test_a_private_opt_in_reads_a_private_entity_and_is_audited(rig: Rig) -> None:
    reply = rig.call("read", {"ref": rig.refs["private"], "sensitive": {"level": "private", "reason": "the user asked about the family"}})
    assert not reply.error, reply.raw
    assert reply.data["sensitivity"] == "private"
    (line,) = rig.c.audit.query(verb="entity.read", limit=1)
    assert line.consent == "agent"
    assert line.exposed == [{"ref": rig.refs["private"], "level": "private"}]
    assert dig(line.args_redacted, "sensitive", "reason") == "the user asked about the family"


def test_a_private_opt_in_does_not_reach_restricted(rig: Rig) -> None:
    reply = rig.call("read", {"ref": rig.refs["restricted"], "sensitive": {"level": "private", "reason": "asked"}})
    assert reply.code == "restricted"


def test_the_owner_approves_a_restricted_find(rig: Rig) -> None:
    args = {"parent": rig.refs["restricted"], "sensitive": {"level": "restricted", "reason": "lab results for the visit"}}
    reply = rig.call("find", args, answer="approve")
    assert not reply.error, reply.raw
    rows = reply.rows("items")
    assert _refs(rows) == {rig.refs["restricted_child"], rig.refs["restricted_register"]}
    assert {r["sensitivity"] for r in rows} == {"restricted"}
    assert any("lab results for the visit" in p for p in rig.prompts)
    (line,) = rig.c.audit.query(verb="graph.query", limit=1)
    assert line.consent == "user"


def test_the_owner_declines(rig: Rig) -> None:
    args = {"ref": rig.refs["restricted"], "sensitive": {"level": "restricted", "reason": "asked"}}
    assert rig.call("read", args, answer="deny").code == "consent_declined"
    assert rig.call("read", args, answer="cancel").code == "consent_declined"
    (line,) = rig.c.audit.query(verb="entity.read", limit=1)
    assert line.consent == "declined"


def test_a_client_that_cannot_elicit_is_refused(rig: Rig) -> None:
    args = {"ref": rig.refs["restricted"], "sensitive": {"level": "restricted", "reason": "asked"}}
    reply = rig.call("read", args)
    assert reply.code == "consent_unavailable"
    assert rig.prompts == []


def test_a_normal_call_audits_no_exposure(rig: Rig) -> None:
    rig.call("read", {"ref": rig.refs["normal"]})
    (line,) = rig.c.audit.query(verb="entity.read", limit=1)
    assert line.exposed is None
    assert line.consent is None


# --- read(refs=…): each ref withheld, consented and audited as a read of its own (ADR 0074) ----------


def test_a_batch_read_withholds_each_sensitive_ref_as_a_single_read_does(rig: Rig) -> None:
    refs = [rig.refs["normal"], rig.refs["private"], rig.refs["restricted_child"]]
    reply = rig.call("read", {"refs": refs})
    assert not reply.error, reply.raw
    first, private, restricted = reply.rows("results")
    assert first["ref"] == rig.refs["normal"]
    assert (private["code"], restricted["code"]) == ("private_withheld", "restricted")
    assert reply.leaked() == []
    assert rig.call("read", {"ref": rig.refs["private"]}).code == private["code"]
    assert rig.call("read", {"ref": rig.refs["restricted_child"]}).code == restricted["code"]
    (line,) = rig.c.audit.query(verb="entity.read", limit=1)
    assert line.exposed is None
    assert line.consent is None


def test_a_private_opt_on_one_ref_exposes_only_that_ref_and_is_audited(rig: Rig) -> None:
    opt = {"level": "private", "reason": "the user asked about the family"}
    reply = rig.call("read", {"refs": [rig.refs["normal"], {"ref": rig.refs["private"], "sensitive": opt}, rig.refs["private_child"]]})
    assert not reply.error, reply.raw
    first, opted, still = reply.rows("results")
    assert first["ref"] == rig.refs["normal"]
    assert opted["sensitivity"] == "private"
    assert still["code"] == "private_withheld"
    rows = rig.c.audit.query(verb="entity.read", limit=10)
    assert rows[0].exposed == [{"ref": rig.refs["private"], "level": "private"}]
    assert rows[0].consent == "agent"


def test_the_owner_approves_a_restricted_batch_read_for_each_ref(rig: Rig) -> None:
    default = {"level": "restricted", "reason": "lab results for the visit"}
    both = [rig.refs["restricted_child"], rig.refs["restricted_register"]]
    reply = rig.call("read", {"sensitive": default, "refs": both}, answer="approve")
    assert not reply.error, reply.raw
    assert [r["ref"] for r in reply.rows("results")] == both
    assert {r["sensitivity"] for r in reply.rows("results")} == {"restricted"}
    assert len(rig.prompts) == len(both)
    (line,) = rig.c.audit.query(verb="entity.read", limit=1)
    assert {e["ref"] for e in line.exposed or []} == set(both)
    assert line.consent == "user"


def test_a_declined_consent_is_asked_once_and_refuses_the_rest_of_the_call(rig: Rig) -> None:
    three = [rig.refs["restricted_child"], rig.refs["restricted_register"], rig.refs["restricted"]]
    reply = rig.call("read", {"sensitive": {"level": "restricted", "reason": "asked"}, "refs": three}, answer="deny")
    assert [r["code"] for r in reply.rows("results")] == ["consent_declined"] * 3
    assert len(rig.prompts) == 1
    assert reply.leaked() == []
    (line,) = rig.c.audit.query(verb="entity.read", limit=1)
    assert line.consent == "declined"
    assert line.exposed is None


def test_an_unavailable_consent_refuses_each_ref_with_no_prompt(rig: Rig) -> None:
    both = [rig.refs["normal"], rig.refs["restricted_child"]]
    reply = rig.call("read", {"sensitive": {"level": "restricted", "reason": "asked"}, "refs": both})
    assert [r["code"] for r in reply.rows("results")] == ["consent_unavailable"] * 2
    assert reply.leaked() == []
    assert rig.prompts == []


def test_the_audit_row_records_the_worst_consent_not_the_last(rig: Rig) -> None:
    refs = [rig.refs["restricted_child"], rig.refs["restricted_register"], rig.refs["restricted"]]
    args = {"sensitive": {"level": "restricted", "reason": "asked"}, "refs": refs}
    reply = rig.call("read", args, answer=["approve", "deny", "approve"])
    codes = [r.get("code") for r in reply.rows("results")]
    assert codes == [None, "consent_declined", "consent_declined"]
    assert len(rig.prompts) == 2
    (line,) = rig.c.audit.query(verb="entity.read", limit=1)
    assert line.consent == "declined"
    assert {e["ref"] for e in line.exposed or []} == {rig.refs["restricted_child"]}
    # An agent's private word after the owner's approval does not lower it.
    opt = {"level": "private", "reason": "asked"}
    mixed = [rig.refs["restricted_child"], {"ref": rig.refs["private"], "sensitive": opt}]
    rig.call("read", {"sensitive": {"level": "restricted", "reason": "asked"}, "refs": mixed}, answer="approve")
    (line,) = rig.c.audit.query(verb="entity.read", limit=1)
    assert line.consent == "user"


def test_the_owner_is_asked_at_most_three_times_in_one_call(rig: Rig) -> None:
    five = [rig.refs["restricted_child"]] * 5
    reply = rig.call("read", {"sensitive": {"level": "restricted", "reason": "asked"}, "refs": five}, answer="approve")
    codes = [r.get("code") for r in reply.rows("results")]
    assert codes == [None, None, None, "consent_limit", "consent_limit"]
    assert len(rig.prompts) == 3


def test_a_batch_read_audits_a_row_per_ref_and_one_for_the_call_listing_every_exposure(rig: Rig) -> None:
    """The ref reads are nested verb calls: they join the call (one exposure record) and each emits its own row."""
    opt = {"level": "private", "reason": "asked"}
    refs = [rig.refs["normal"], {"ref": rig.refs["private"], "sensitive": opt}, {"ref": rig.refs["person"], "sensitive": opt}]
    rig.call("read", {"refs": refs})
    rows = rig.c.audit.query(verb="entity.read", limit=10)
    assert len(rows) == len(refs) + 1
    call_row = rows[0]  # the newest: the batch's own, written last
    assert call_row.args_redacted.get("refs") is not None
    assert {e["ref"] for e in call_row.exposed or []} == {rig.refs["private"], rig.refs["person"]}
    # The rows of the refs carry the call's exposure so far: a later ref's row repeats an earlier one's.
    assert sorted(len(r.exposed or []) for r in rows) == [0, 1, 2, 2]


# --- principals, jobs, lowering ----------------------------------------------------


def test_the_cli_sees_everything(rig: Rig) -> None:
    page = asyncio.run(rig.c.graph_router.query(type_="decision"))
    assert {rig.refs["private_child"], rig.refs["restricted_child"]} <= {r.ref for r in page.items}


def test_an_in_process_job_sees_normal_only(rig: Rig) -> None:
    from a2kay.jobsdk.ctx import JobContext  # noqa: PLC0415

    ctx = JobContext(entity_router=rig.c.entity_router, graph_router=rig.c.graph_router, meta_router=rig.c.meta_router, job="tally")
    rows = {r.ref for r in ctx.list(type_="decision").items}
    assert rig.refs["private_child"] not in rows
    assert rig.refs["decision"] in rows


def test_a_job_principal_cannot_opt_in(rig: Rig) -> None:
    with entered(Call(principal="job:tally")):
        page = asyncio.run(
            rig.c.graph_router.query(type_="decision", sensitive={"level": "private", "reason": "a job says so"})  # type: ignore[arg-type]
        )
    assert rig.refs["private_child"] not in {r.ref for r in page.items}


def test_an_agent_cannot_unmark_an_entity(rig: Rig) -> None:
    ref = rig.refs["source"]
    reply = rig.call("update", {"ref": ref, "version": "x", "force": True, "fields": {"sensitivity": None}})
    assert reply.code == "sensitivity_lower"
    lowered = rig.call("update", {"ref": rig.refs["private"], "version": "x", "force": True, "fields": {"sensitivity": "private"}})
    assert not lowered.error  # same level: no change, no refusal
    node = rig.c.graph.get_node(f"kay://entity/{ref}")
    assert node is not None
    assert node.sensitivity == "restricted"


def test_an_agent_cannot_move_an_entity_out_of_its_container(rig: Rig) -> None:
    reply = rig.call("update", {"ref": rig.refs["private_child"], "version": "x", "force": True, "parent": rig.refs["normal"]})
    assert reply.code == "sensitivity_lower"


def test_an_agent_may_raise_a_mark(rig: Rig) -> None:
    reply = rig.call("update", {"ref": rig.refs["note"], "version": "x", "force": True, "fields": {"sensitivity": "private"}})
    assert not reply.error, reply.raw


def test_visibility_constants_order() -> None:
    assert NORMAL.ceiling < PRIVATE.ceiling < FULL.ceiling


def test_the_internal_spoke_sees_normal_only(rig: Rig) -> None:
    """The other job backend: a loopback job's calls arrive over the spoke, never as the CLI."""
    from fastmcp import Client  # noqa: PLC0415

    from a2kay.mcp.server import build_internal_server  # noqa: PLC0415

    async def go() -> dict[str, object]:
        async with Client(build_internal_server(rig.c)) as client:
            result = await client.call_tool("graph_query", {"type": "decision"})
        return as_map(result.structured_content)

    found = asyncio.run(go())
    rows = {as_str(r["ref"]) for r in maps(as_map(found.get("result", found))["items"])}
    assert rig.refs["private_child"] not in rows
    assert rig.refs["decision"] in rows


def test_a_passage_masks_a_link_to_a_withheld_entity(rig: Rig) -> None:
    reply = rig.call("find", {"text": "Checked"})
    (row,) = [r for r in reply.rows("items") if r["ref"] == rig.refs["note"]]
    text = " ".join(as_str(p["text"]) for p in maps(row["passages"]))
    assert f"[[{rig.refs['restricted']}]]" in text
    assert reply.leaked() == []


def _with_sensitive_fields(rig: Rig) -> str:
    """The note kind with a private scalar field in its summary and private inline items."""
    from a2kay.core.schema import FieldSpec  # noqa: PLC0415

    schema = rig.c.ontology.get("note")
    fields = [f.model_copy(update={"sensitivity": "private"}) if f.name == "statements" else f for f in schema.fields if not f.inherited]
    fields.append(FieldSpec(name="mood", sensitivity="private"))
    rig.c.ontology.upsert(schema.model_copy(update={"fields": tuple(fields), "summary": ("mood",)}))
    made = asyncio.run(
        rig.c.entity_router.create(
            type_="note", title="Diary day", fields={"mood": "CANARY-FIELD", "statements": [{"content": "CANARY-FIELD felt"}]}
        )
    )
    return made.ref


def test_a_sensitive_field_is_no_filter_facet_order_or_summary(rig: Rig) -> None:
    ref = _with_sensitive_fields(rig)
    assert rig.call("find", {"type": "note", "where": {"mood": "CANARY-FIELD"}}).code == "private_withheld"
    assert rig.call("find", {"type": "note", "where": {"mood!=": "x"}}).code == "private_withheld"
    assert rig.call("find", {"type": "note", "counts": ["mood"]}).code == "private_withheld"
    assert rig.call("find", {"type": "note", "order": "-mood"}).code == "private_withheld"
    listed = rig.call("find", {"type": "note"})
    assert ref in _refs(listed.rows("items"))
    assert listed.leaked() == []
    opted = rig.call("find", {"type": "note", "where": {"mood": "CANARY-FIELD"}, "sensitive": {"level": "private", "reason": "asked"}})
    assert _refs(opted.rows("items")) == {ref}


def test_items_of_a_sensitive_inline_field_are_withheld(rig: Rig) -> None:
    _with_sensitive_fields(rig)
    reply = rig.call("find", {"type": "statement"})
    assert "items" not in reply.data  # an empty list is left out
    assert reply.leaked() == []
    assert rig.call("find", {"type": "statement"}, answer=None).data.get("withheld") == 1
    full = asyncio.run(rig.c.graph_router.query(type_="statement"))
    assert len(full.items) == 1


@pytest.mark.parametrize(("verb", "where"), [("read", "ref"), ("find", "parent")])
def test_a_surface_that_cannot_ask_fails_the_call_never_the_mount(rig: Rig, verb: str, where: str) -> None:
    """A restricted read asks the owner (mcp-http's degradation, shelf ADR 0037): every surface lists the verb, and the one
    without a way to ask refuses that call with `consent_unavailable`, over MCP and over the HTTP route's own call path."""
    args: dict[str, object] = {where: rig.refs["restricted"], "sensitive": {"level": "restricted", "reason": "asked"}}

    async def run() -> tuple[list[bool], Outcome, ToolResult]:
        # `Surface.HTTP.mounts` compares operation ids to tool names, which an overloaded tool (`read`, `read_2`) never equals.
        operations = {op["operationId"] for path in json.loads(await verbs.document(rig.server))["paths"].values() for op in path.values()}
        mounted = [await surface.mounts(rig.server) for surface in Surface if surface is not Surface.HTTP]
        mounted.append({t.name for t in await rig.server.list_tools()} <= operations)
        plain = await Surface.MCP_PLAIN.call(rig.server, verb, args)
        return mounted, plain, await rig.server.call_tool(verb, args)

    mounted, plain, over_http = asyncio.run(run())
    assert all(mounted)
    assert not plain.ok
    assert over_http.is_error
    assert over_http.structured_content is not None
    assert over_http.structured_content["error"]["code"] == "consent_unavailable"
