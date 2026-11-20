"""The entity page's related panels (``ui/panels.js``, ADR 0078, a2kay-d824.2).

The page asks one kind-shaped list of questions per entity and draws the answers as panels. This runs the module under
node (``plan`` writes the questions, ``shape`` turns an answer into rows) and answers every question with the real
``find`` verb over a throwaway vault, so a panel can neither ask something the verb refuses nor show what it returned wrong.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from tests._helpers import run
from tests._vault import init_and_build
from tests.ui._node import js_map

if TYPE_CHECKING:
    from a2kay.app import Components

_NOW = "2026-11-11"
_CALL = "conversation/2026-10-06_10-00-00Z"


def _node(ops: list[dict[str, Any]]) -> list[Any]:
    expression = 'x.op === "plan" ? m.plan(x.entity, new Map(Object.entries(x.kinds))) : m.shape(x.panel, x.entity, x.answer, x.now)'
    return js_map("panels.js", expression, ops)


def _kinds(c: Components) -> dict[str, Any]:
    """The ontology as the UI reads it: the real ``ontology_ui`` verb, by kind name."""
    model = run(c.ontology_router.ui()).model_dump(mode="json", exclude_none=True)
    return {k["name"]: k for k in model["kinds"]}


@pytest.fixture(scope="module")
def vault(tmp_path_factory: pytest.TempPathFactory) -> Components:
    root = tmp_path_factory.mktemp("panels")
    c = init_and_build("kay-demo", vault_root=root / "vault", config_root=root / "config")
    create = c.entity_router.create
    run(create(type_="person", id_="robin-vale", title="Robin Vale", body="Harbor pilot.\n"))
    run(create(type_="project", id_="7", title="Harbor migration", body="## What\nMove the harbor.\n"))
    run(
        create(
            type_="conversation",
            id_="2026-10-06_10-00-00Z",
            title="Harbor weekly",
            fields={"started_at": "2026-10-06T10:00:00Z", "people": ["person/robin-vale"], "projects": ["project/7"]},
            body=(
                "## Summary\nShip on Friday.\n\n## Action items\n"
                "- [ ] (me) Send the tide report 📅 2026-10-10\n- [x] (others) Book the pilot boat\n"
            ),
        )
    )
    run(
        create(
            type_="task",
            id_="43",
            title="Chart the buoys",
            fields={"status": "open", "sources": [_CALL]},
            body="Chart.\n",
            parent="project/7",
        )
    )
    return c


def _answer(c: Components, query: dict[str, Any]) -> dict[str, Any]:
    args = {("type_" if k == "type" else k): v for k, v in query.items()}
    page: dict[str, Any] = run(c.graph_router.query(**args)).model_dump(mode="json", by_alias=True, exclude_none=True)
    return page


def _facts(row: dict[str, Any]) -> str:
    """What a row says under its name, in words: its facts, ` | ` apart."""
    return " | ".join(str(f["text"]) for f in row.get("facts", []))


def _panels(c: Components, ref: str) -> dict[str, list[tuple[str, str, str, str]]]:
    """Every panel of ``ref`` as the page would draw it: title -> rows of (kind, title, sub, chip)."""
    entity = run(c.entity_router.read(ref=ref)).model_dump(mode="json", by_alias=True, exclude_none=True)
    (plans,) = _node([{"op": "plan", "entity": entity, "kinds": _kinds(c)}])
    answers = [_answer(c, p["query"]) if p.get("query") else None for p in plans]
    shaped = _node([{"op": "shape", "panel": p, "entity": entity, "answer": a, "now": _NOW} for p, a in zip(plans, answers, strict=True)])
    return {s["title"]: sorted((r["ref"].split("/")[0], r["title"], _facts(r), r.get("chip", "")) for r in s["rows"]) for s in shaped}


def test_a_call_shows_its_action_items_people_projects_and_the_tasks_filed_from_it(vault: Components) -> None:
    got = _panels(vault, _CALL)
    assert got["Action items"] == [
        ("action_item", "Book the pilot boat", "others", "done"),
        ("action_item", "Send the tide report", "me | overdue by 4 weeks | 5 weeks old", "open"),
    ]
    assert got["People"] == [("person", "Robin Vale", "", "")]
    assert got["Projects"] == [("project", "Harbor migration", "", "")]
    assert got["Tasks"] == [("task", "Chart the buoys", "soon", "open")]
    assert got["Linked from"] == [
        ("action_item", "Book the pilot boat", "", "Action item"),
        ("action_item", "Send the tide report", "", "Action item"),
        ("task", "Chart the buoys", "", "Task"),
    ]
    assert "Links" not in got, "every link of a call is already in a panel of its own"


def test_a_person_shows_the_calls_and_projects_around_them(vault: Components) -> None:
    got = _panels(vault, "person/robin-vale")
    assert got["Conversations"] == [("conversation", "Harbor weekly", "last month | call", "")]


def test_a_project_shows_its_action_items_calls_and_what_it_contains(vault: Components) -> None:
    got = _panels(vault, "project/7")
    assert got["Action items"] == [
        ("action_item", "Book the pilot boat", "others", "done"),
        ("action_item", "Send the tide report", "me | overdue by 4 weeks | 5 weeks old", "open"),
    ]
    assert got["Conversations"] == [("conversation", "Harbor weekly", "last month | call", "")]
    assert got["Contains"] == [("task", "Chart the buoys", "", "Task")]


def test_a_task_shows_the_calls_it_came_from(vault: Components) -> None:
    got = _panels(vault, "task/43")
    assert got["Sources"] == [("conversation", "Harbor weekly", "", "")]


def test_an_overdue_open_item_is_marked_late(vault: Components) -> None:
    entity = run(vault.entity_router.read(ref=_CALL)).model_dump(mode="json", by_alias=True, exclude_none=True)
    (plans,) = _node([{"op": "plan", "entity": entity, "kinds": _kinds(vault)}])
    panel = next(p for p in plans if p["title"] == "Action items")
    (shaped,) = _node([{"op": "shape", "panel": panel, "entity": entity, "answer": _answer(vault, panel["query"]), "now": _NOW}])
    tones = {r["title"]: r.get("tone") for r in shaped["rows"]}
    assert tones == {"Send the tide report": "late", "Book the pilot boat": "done"}


def _kind(name: str, **over: Any) -> dict[str, Any]:
    return {"name": name, "storage": "file", "shape": "leaf", "time": [], "summary": [], "fields": [], "incoming": [], **over}


def _fixture_kinds() -> dict[str, Any]:
    """A kind the UI has never heard of, linking to ``person``, with hints: the ontology alone says what a page shows."""
    link = {"type": "link", "link_to": ["person"], "many": False}
    return {
        "person": _kind("person", incoming=[{"kind": "harbor_log", "field": "pilot"}]),
        "harbor_log": _kind(
            "harbor_log",
            fields=[
                {"name": "pilot", **link},
                {"name": "depth", "type": "int"},
                {"name": "tide", "type": "string"},
                {"name": "berth", **link},
            ],
            ui={"hide": ["berth"], "order": ["pilot"], "together": [["depth", "tide"]]},
        ),
    }


def _plan(ref: str, kinds: dict[str, Any], **entity: Any) -> list[dict[str, Any]]:
    (plans,) = _node([{"op": "plan", "entity": {"ref": ref, **entity}, "kinds": kinds}])
    out: list[dict[str, Any]] = plans
    return out


def test_a_kind_added_to_the_ontology_gets_panels_with_no_change_to_the_ui() -> None:
    kinds = _fixture_kinds()
    person = {p["title"]: p for p in _plan("person/robin-vale", kinds)}
    assert person["Harbor logs"]["query"]["type"] == "harbor_log"
    assert person["Harbor logs"]["query"]["backlinks_of"] == "person/robin-vale"
    log = [p["title"] for p in _plan("harbor_log/1", kinds)]
    assert log == ["Pilot", "Linked from"], "the berth panel is hidden by the kind's own hint"


def test_a_kind_is_drawn_without_a_definition_with_the_links_it_has() -> None:
    plans = _plan("mystery/1", {}, links=[{"dir": "out", "edge": "ref", "ref": "person/x", "title": "X"}])
    assert [p["title"] for p in plans] == ["Links", "Linked from"]


def test_fields_follow_the_kinds_order_hide_and_together_hints() -> None:
    entity = {"ref": "harbor_log/1", "fields": {"tide": "high", "pilot": "person/x", "depth": 4, "berth": "person/y", "note": "ok"}}
    (blocks,) = js_map(
        "panels.js", "m.fieldLayout(x.entity, new Map(Object.entries(x.kinds)))", [{"entity": entity, "kinds": _fixture_kinds()}]
    )
    names = [b["name"] if "name" in b else [e["name"] for e in b["group"]] for b in blocks]
    assert names == [["tide", "depth"], "note"], "links go to their panels; the depth and tide fields are one block"


def test_a_link_whose_target_is_gone_is_left_out_instead_of_breaking_the_panel() -> None:
    entity = {
        "ref": "project/zephyr-launch",
        "fields": {},
        "links": [
            {"dir": "out", "edge": "owner", "title": "Gone"},
            {"dir": "out", "ref": "person/robin-vale", "title": "Robin Vale", "edge": "owner"},
        ],
    }
    panel = {"title": "About", "edge": "owner", "row": "plain"}
    (shaped,) = _node([{"op": "shape", "panel": panel, "entity": entity, "answer": None, "now": _NOW}])
    assert [r["ref"] for r in shaped["rows"]] == ["person/robin-vale"]
