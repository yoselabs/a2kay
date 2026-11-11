"""The triage queue (``ui/triage.js``, a2kay-d824.3): the open action items of every call, oldest first, overdue and the
owner's own pinned on top, grouped by call, each with its age. The queue's one question is answered by the real ``find``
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


def _queue(c: Components) -> dict[str, Any]:
    (question,) = js_map("triage.js", "m.QUERY", [None])
    args = {("type_" if k == "type" else k): v for k, v in question.items()}
    page = run(c.graph_router.query(**args)).model_dump(mode="json", by_alias=True, exclude_none=True)
    calls = run(c.graph_router.query(type_="conversation", limit=200)).model_dump(mode="json", by_alias=True, exclude_none=True)
    (queue,) = js_map("triage.js", "m.queue(x.page, x.calls, x.now)", [{"page": page, "calls": calls, "now": _NOW}])
    out: dict[str, Any] = queue
    return out


def _shown(queue: dict[str, Any]) -> list[tuple[str, str, list[tuple[str, str]]]]:
    """Section title, call title, then the rows of that call as (text, what is said under it)."""
    return [
        (s["title"], g["call"]["title"], [(r["title"], " | ".join(f["text"] for f in r["facts"])) for r in g["rows"]])
        for s in queue["sections"]
        for g in s["groups"]
    ]


def test_the_queue_pins_overdue_then_mine_and_groups_by_call_oldest_first(vault: Components) -> None:
    assert _shown(_queue(vault)) == [
        ("Overdue", "Harbor weekly", [("Send the tide report", "me | overdue by 4 weeks | 5 weeks old")]),
        ("Mine", "Berth review", [("Review the berth plan", "me | 3 weeks old")]),
        ("Mine", "Crane call", [("Confirm the crane slot", "me | due next week | 2 days old")]),
        ("Waiting on others", "Harbor weekly", [("Chase the buoys", "others | 5 weeks old")]),
    ]


def test_a_done_item_is_not_in_the_queue(vault: Components) -> None:
    titles = [r["title"] for s in _queue(vault)["sections"] for g in s["groups"] for r in g["rows"]]
    assert "Book the pilot boat" not in titles


def test_the_queue_counts_what_it_holds_and_how_long_the_oldest_has_waited(vault: Components) -> None:
    queue = _queue(vault)
    assert queue["counts"] == {"total": 4, "overdue": 1, "mine": 3, "others": 1}
    assert queue["oldest"] == "5 weeks"


def test_a_row_carries_the_text_an_agent_needs_to_review_it(vault: Components) -> None:
    rows = {r["title"]: r for s in _queue(vault)["sections"] for g in s["groups"] for r in g["rows"]}
    text = rows["Send the tide report"]["copy"]
    assert "Send the tide report" in text
    assert "Harbor weekly" in text
    assert "conversation/2026-10-06_10-00-00Z" in text
    assert "line key" in text.lower()
    assert "confirmed" in text
    assert "dismissed" in text


def test_a_row_links_to_its_call(vault: Components) -> None:
    rows = {r["title"]: r for s in _queue(vault)["sections"] for g in s["groups"] for r in g["rows"]}
    assert rows["Review the berth plan"]["to"] == "conversation/2026-10-20_09-00-00Z"
