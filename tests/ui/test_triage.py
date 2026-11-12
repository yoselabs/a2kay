"""The triage queue (``ui/triage.js``, ADR 0082): every kind whose ontology ``ui.queue`` hint says its items wait, drawn as
age lanes of cards, oldest first. The questions come from the real ontology model and are answered by the real ``find``
verb over a throwaway vault, so the page can neither ask something the verb refuses nor order what it returns wrongly."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from tests._helpers import run
from tests._vault import init_and_build
from tests.ui._node import js_map

if TYPE_CHECKING:
    from a2kay.app import Components

_NOW = "2026-11-11"


def _call(c: Components, id_: str, title: str, started: str, items: str) -> None:
    body = f"## Summary\nTalked.\n\n## Action items\n{items}"
    fields = {"started_at": started}
    run(c.entity_router.create(type_="conversation", id_=id_, title=title, fields=fields, body=body))


@pytest.fixture(scope="module")
def vault(tmp_path_factory: pytest.TempPathFactory) -> Components:
    root = tmp_path_factory.mktemp("triage")
    c = init_and_build("kay-demo", vault_root=root / "vault", config_root=root / "config")
    _call(
        c,
        "2026-10-06_10-00-00Z",
        "Harbor weekly",
        "2026-10-06T10:00:00Z",
        "- [ ] (me) Send the tide report 📅 2026-10-10\n- [ ] (others) Chase the buoys\n- [x] (others) Book the pilot boat\n",
    )
    _call(c, "2026-10-20_09-00-00Z", "Berth review", "2026-10-20T09:00:00Z", "- [ ] (me) Review the berth plan\n")
    _call(c, "2026-11-09_15-00-00Z", "Crane call", "2026-11-09T15:00:00Z", "- [ ] (me) Confirm the crane slot 📅 2026-11-20\n")
    return c


def _kinds(c: Components) -> dict[str, Any]:
    model = run(c.ontology_router.ui()).model_dump(mode="json", exclude_none=True)
    return {k["name"]: k for k in model["kinds"]}


def _queue(c: Components) -> dict[str, Any]:
    kinds = _kinds(c)
    asked = js_map("triage.js", "m.queues(new Map(Object.entries(x))).map((q) => ({kind: q.kind, query: q.query}))", [kinds])[0]
    sources, refs = [], set()
    for ask in asked:
        args = {("type_" if k == "type" else k): v for k, v in ask["query"].items()}
        page = run(c.graph_router.query(**args)).model_dump(mode="json", by_alias=True, exclude_none=True)
        sources.append({"def": kinds[ask["kind"]], "page": page})
        refs |= {i["derived_from"] for i in page["items"] if i.get("derived_from")}
    calls = run(c.graph_router.query(type_="conversation", limit=200)).model_dump(mode="json", by_alias=True, exclude_none=True)
    titles = {i["ref"]: i["title"] for i in calls["items"]}
    expression = "m.queue(x.sources, x.titles, x.now)"
    (queue,) = js_map("triage.js", expression, [{"sources": sources, "titles": titles, "now": _NOW}])
    out: dict[str, Any] = queue
    return out


def _lanes(queue: dict[str, Any]) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """Lane title, then its cards as (text, the call it came from, what is said under it)."""
    return [
        (lane["title"], [(c["title"], c["origin"]["title"], " | ".join(f["text"] for f in c["facts"])) for c in lane["cards"]])
        for lane in queue["lanes"]
    ]


def test_the_queue_is_age_lanes_oldest_first_with_each_item_its_call_and_facts(vault: Components) -> None:
    assert _lanes(_queue(vault)) == [
        (
            "Waited over a month",
            [
                ("Send the tide report", "Harbor weekly", "me | overdue by 4 weeks | 5 weeks old"),
                ("Chase the buoys", "Harbor weekly", "others | 5 weeks old"),
            ],
        ),
        ("Two to four weeks", [("Review the berth plan", "Berth review", "me | 3 weeks old")]),
        ("Under two weeks", [("Confirm the crane slot", "Crane call", "me | due next week | 2 days old")]),
    ]


def test_a_done_item_is_not_in_the_queue(vault: Components) -> None:
    titles = [c["title"] for lane in _queue(vault)["lanes"] for c in lane["cards"]]
    assert "Book the pilot boat" not in titles


def test_the_queue_counts_what_it_holds_and_how_long_the_oldest_has_waited(vault: Components) -> None:
    queue = _queue(vault)
    assert queue["counts"] == {"total": 4, "overdue": 1, "mine": 3, "others": 1}
    assert queue["oldest"] == "5 weeks"
    assert queue["total"] == 4


def test_an_overdue_card_is_marked_late(vault: Components) -> None:
    cards = {c["title"]: c for lane in _queue(vault)["lanes"] for c in lane["cards"]}
    assert cards["Send the tide report"]["tone"] == "late"
    assert "tone" not in cards["Chase the buoys"]


def test_a_card_carries_the_text_an_agent_needs_to_review_it(vault: Components) -> None:
    cards = {c["title"]: c for lane in _queue(vault)["lanes"] for c in lane["cards"]}
    text = cards["Send the tide report"]["copy"]
    assert "Send the tide report" in text
    assert "Harbor weekly" in text
    assert "conversation/2026-10-06_10-00-00Z" in text
    assert "line_key:" in text
    assert "confirmed" in text
    assert "dismissed" in text
    assert "update" in text and "review={line_key, decision}" in text  # the MCP verb an agent has; there is no MCP "review" verb


def test_a_card_links_to_its_call(vault: Components) -> None:
    cards = {c["title"]: c for lane in _queue(vault)["lanes"] for c in lane["cards"]}
    assert cards["Review the berth plan"]["to"] == "conversation/2026-10-20_09-00-00Z"


def test_a_kind_given_a_queue_hint_gets_a_question_with_no_change_to_the_ui() -> None:
    hint = {"queue": {"status": "state", "waiting": "pending", "owner": "pilot", "due": "eta"}}
    kinds = {
        "berth_request": {
            "name": "berth_request",
            "ui": hint,
            "fields": [
                {"name": "state", "type": "string", "classes": {"pending": ["asked"]}},
                {"name": "pilot", "type": "string"},
                {"name": "eta", "type": "datetime"},
                {"name": "notes", "type": "string", "many": True},
            ],
            "time": [],
            "summary": [],
        },
        "person": {"name": "person", "fields": [], "time": [], "summary": []},
    }
    (asked,) = js_map("triage.js", "m.queues(new Map(Object.entries(x))).map((q) => ({kind: q.kind, query: q.query}))", [kinds])
    assert asked == [
        {
            "kind": "berth_request",
            "query": {
                "type": "berth_request",
                "where": {"state": "@pending"},
                "fields": ["state", "pilot", "eta"],
                "order": "when",
                "limit": 200,
            },
        }
    ]


def test_an_empty_test_queue_asks_for_every_item_and_keeps_those_whose_field_is_blank() -> None:
    kinds = {
        "ask": {
            "name": "ask",
            "ui": {"queue": {"empty": "answer"}},
            "fields": [{"name": "answer", "type": "string"}, {"name": "on", "type": "datetime"}],
            "time": ["on"],
            "summary": [],
        }
    }
    (asked,) = js_map("triage.js", "m.queues(new Map(Object.entries(x))).map((q) => q.query)", [kinds])
    assert "where" not in asked[0]
    items = [
        {"ref": "ask/1", "title": "Open", "when": "2026-11-01T10:00:00Z", "fields": {}},
        {"ref": "ask/2", "title": "Answered", "when": "2026-11-02T10:00:00Z", "fields": {"answer": "yes"}},
    ]
    sources = [{"def": kinds["ask"], "page": {"items": items, "total": 2}}]
    (queue,) = js_map("triage.js", "m.queue(x.sources, {}, x.now)", [{"sources": sources, "now": _NOW}])
    titles = [c["title"] for lane in queue["lanes"] for c in lane["cards"]]
    assert titles == ["Open"]
    assert queue["total"] == 1
    assert queue["counts"]["others"] == 0  # an ask has no owner field: it is not "waiting on others"


def test_an_open_ask_is_in_the_queue_of_the_real_ontology_until_it_is_answered(tmp_path: Any) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    run(c.entity_router.create(type_="ask", title="Was this one call?", fields={"asked_by": "housekeeping", "on": "2026-11-09T15:00:00Z"}))
    assert [card["title"] for lane in _queue(c)["lanes"] for card in lane["cards"]] == ["Was this one call?"]
    version = run(c.entity_router.read(ref="ask/1")).meta.version
    run(c.entity_router.update(ref="ask/1", version=version, fields={"answer": "yes"}))
    assert _queue(c)["lanes"] == []
