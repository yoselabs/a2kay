"""What the web UI needs from the wire, which agents use too (mcp-wire-v2 task 7).

`docs/research/mcp-feedback/ui-needs-response.md`, "Added to mcp-wire-v2 now": the roots of
the tree, child counts on rows, ordering by title, a kind's whole field definitions, a
title-prefix name match, the conflict carrying the read model, an HTML renderer hook beside
the result, and the UI's calls audited as `ui`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from fastmcp.client.client import CallToolResult
from mcp.types import TextContent

from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import decider, run, structured
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.wire.models import FindPage


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _tree(c: Components) -> None:
    e = c.entity_router
    run(e.create(type_="project", title="Acme Rollout", body="Notes.\n"))
    run(e.create(type_="project", title="Fabrikam Pilot", body="Notes.\n"))
    run(e.create(type_="project", title="Contoso Move", body="Notes.\n"))
    for title in ("Use DuckDB", "Keep one manifest", "Drop the pilot"):
        run(e.create(type_="decision", fields=decider(e), title=title, parent="project/acme-rollout", body="Notes.\n"))


def _refs(page: FindPage) -> list[str]:
    return [row.ref for row in page.items]


# --- 7.1 the roots ------------------------------------------------------------------


def test_parent_slash_lists_the_roots(c: Components) -> None:
    _tree(c)
    roots = run(c.graph_router.query(parent="/"))
    assert set(_refs(roots)) == {"project/acme-rollout", "project/fabrikam-pilot", "project/contoso-move", "person/ada-quill"}
    assert _refs(run(c.graph_router.query(parent="/", type_="decision"))) == []
    assert _refs(run(c.graph_router.query(parent="/", type_="project", order="title", limit=1))) == ["project/acme-rollout"]


# --- 7.2 child counts ----------------------------------------------------------------


def test_a_container_row_carries_its_child_count(c: Components) -> None:
    _tree(c)
    rows = {row.ref: row for row in run(c.graph_router.query(type_="project")).items}
    assert rows["project/acme-rollout"].children == 3
    assert rows["project/fabrikam-pilot"].children is None
    dumped = rows["project/fabrikam-pilot"].model_dump(mode="json")
    assert "children" not in dumped


def test_ancestors_and_links_carry_the_count(c: Components) -> None:
    _tree(c)
    run(c.entity_router.create(type_="project", title="Zephyr Notes", body="See [[project/acme-rollout]]."))
    decision = run(c.entity_router.read(ref="decision/1"))
    assert decision.ancestors[-1].ref == "project/acme-rollout"
    assert decision.ancestors[-1].children == 3
    zephyr = run(c.entity_router.read(ref="project/zephyr-notes"))
    (row,) = [r for r in zephyr.links if r.ref == "project/acme-rollout"]
    assert row.children == 3


# --- 7.3 order by title --------------------------------------------------------------


def test_order_by_title_both_ways(c: Components) -> None:
    _tree(c)
    up = _refs(run(c.graph_router.query(type_="project", order="title")))
    down = _refs(run(c.graph_router.query(type_="project", order="-title")))
    assert up == ["project/acme-rollout", "project/contoso-move", "project/fabrikam-pilot"]
    assert down == list(reversed(up))


# --- 7.4 a kind's whole field definitions --------------------------------------------


def test_intro_kind_returns_every_part_of_a_field(c: Components) -> None:
    kind = run(c.meta_router.intro(purpose="write", kinds=["ask"])).kinds[0]
    assert kind is not None
    fields = {f.name: f for f in kind.fields}
    assert fields["answer"].one_of == "options"
    assert fields["options"].list is True
    assert fields["answer"].list is None
    assert fields["aliases"].inherited_from == "base"
    assert fields["title"].inherited_from is None  # ask declares its own title


def test_describe_drops_nothing_intro_kind_shows(c: Components) -> None:
    described = {f.name: f for f in run(c.ontology_router.describe(type_="ask")).fields}
    assert described["answer"].one_of == "options"
    person = {f.name: f for f in run(c.ontology_router.describe(type_="person")).fields}
    inline = [f for f in person.values() if f.fields]
    assert inline, "an inline kind's nested fields are described"


# --- 7.5 a title prefix is a name hit ------------------------------------------------


def test_a_title_prefix_is_a_name_hit_after_the_exact_ones(c: Components) -> None:
    run(c.entity_router.create(type_="project", title="Acme Rollout Plan", body="Notes.\n"))
    run(c.entity_router.create(type_="project", title="Acme", body="Notes.\n"))
    page = run(c.graph_router.query(text="acme"))
    named = [row.ref for row in page.items if row.match == "name"]
    assert named[:2] == ["project/acme", "project/acme-rollout-plan"]
    assert [row for row in run(c.graph_router.query(text="ac")).items if row.match == "name"] == []


def test_a_code_under_a_name_is_no_name_hit(c: Components) -> None:
    """An alias that continues the text with `:` or `/` is a code under it (`P160:S102` under
    `P160`), not a name for it (a2kay-p0h0.16): R189's 1,288 signals each counted as a name."""
    run(c.entity_router.create(type_="project", title="AI factory", fields={"aliases": ["P160"]}, body="Notes.\n"))
    for n in (1, 2):
        run(c.entity_router.create(type_="project", title=f"Signal {n}", fields={"aliases": [f"P160:S{n}", f"P160/S{n}"]}, body="Notes.\n"))
    run(c.entity_router.create(type_="project", title="P160 retrospective", body="Notes.\n"))

    page = run(c.graph_router.query(text="P160"))

    assert [(row.title, row.match) for row in page.items if row.match == "name"] == [("AI factory", "name"), ("P160 retrospective", "name")]


# --- 7.7 a renderer adds HTML beside the result --------------------------------------


def _call(
    c: Components, renderer: Callable[[str, dict[str, object]], str | None] | None, name: str, args: dict[str, object]
) -> CallToolResult:
    async def go() -> CallToolResult:
        async with Client(fastmcp_server_from_components(c, renderer=renderer)) as client:
            result = await client.call_tool(name, args, raise_on_error=False)
            assert isinstance(result, CallToolResult)
            return result

    return run(go())


def _text(result: CallToolResult) -> str:
    block = result.content[0]
    assert isinstance(block, TextContent)
    return block.text


def test_a_renderer_adds_html_to_meta_only(c: Components) -> None:
    run(c.entity_router.create(type_="project", title="Acme Rollout", body="Notes.\n"))

    def render(tool: str, result: dict[str, object]) -> str | None:
        return f"<h1>{result['title']}</h1>" if tool == "read" else None

    plain = _call(c, None, "read", {"ref": "project/acme-rollout"})
    rendered = _call(c, render, "read", {"ref": "project/acme-rollout"})
    assert (rendered.meta or {})["a2kay/html"] == "<h1>Acme Rollout</h1>"
    assert structured(rendered) == structured(plain)
    assert _text(rendered) == _text(plain)
    assert "a2kay/html" not in (plain.meta or {})
    # A tool the renderer does not render, and a failing call, carry no HTML.
    assert "a2kay/html" not in (_call(c, render, "find", {"type": "project"}).meta or {})
    assert "a2kay/html" not in (_call(c, render, "read", {"ref": "project/nope"}).meta or {})


# --- 7.8 the UI's calls are audited as `ui` -------------------------------------------


def test_a_call_from_the_ui_client_is_audited_as_ui(c: Components) -> None:
    from mcp.types import Implementation  # noqa: PLC0415

    run(c.entity_router.create(type_="project", title="Acme Rollout", body="Notes.\n"))

    async def go() -> None:
        server = fastmcp_server_from_components(c)
        async with Client(server, client_info=Implementation(name="a2kay-ui", version="1")) as client:
            await client.call_tool("read", {"ref": "project/acme-rollout"})

    run(go())
    rows = c.audit.query(verb="entity.read")
    assert [r.principal for r in rows] == ["ui"]
