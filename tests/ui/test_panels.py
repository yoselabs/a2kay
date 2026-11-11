"""The entity page's related panels (``ui/panels.js``, ADR 0078, a2kay-d824.2).

The page asks one kind-shaped list of questions per entity and draws the answers as panels. This runs the module under
node (``plan`` writes the questions, ``shape`` turns an answer into rows) and answers every question with the real
``find`` verb over a throwaway vault, so a panel can neither ask something the verb refuses nor show what it returned wrong.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from a2kay.app import Components

_UI = Path(__file__).resolve().parents[2] / "src" / "a2kay" / "ui"
_DRIVER = f"""
import {{ plan, shape }} from {json.dumps((_UI / "panels.js").as_uri())};
let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const ops = JSON.parse(raw);
process.stdout.write(JSON.stringify(ops.map((o) => (o.op === "plan" ? plan(o.entity) : shape(o.panel, o.entity, o.answer, o.now)))));
"""
_NOW = "2026-11-11"
_CALL = "conversation/2026-10-06_10-00-00Z"


def _node(ops: list[dict[str, Any]]) -> list[Any]:
    node = shutil.which("node")
    assert node, "node is pinned in mise.toml and the gate's dclint step needs it too"
    cmd = [node, "--input-type=module", "-e", _DRIVER]
    done = subprocess.run(cmd, input=json.dumps(ops), capture_output=True, text=True, check=False, timeout=60)
    assert done.returncode == 0, done.stderr
    out: list[Any] = json.loads(done.stdout)
    return out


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
    (plans,) = _node([{"op": "plan", "entity": entity}])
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
    assert got["Tasks from this call"] == [("task", "Chart the buoys", "", "open")]
    assert got["Linked from"] == [
        ("action_item", "Book the pilot boat", "", "Action item"),
        ("action_item", "Send the tide report", "", "Action item"),
        ("task", "Chart the buoys", "", "Task"),
    ]
    assert "Links" not in got, "every link of a call is already in a panel of its own"


def test_a_person_shows_the_calls_and_projects_around_them(vault: Components) -> None:
    got = _panels(vault, "person/robin-vale")
    assert got["Recent calls"] == [("conversation", "Harbor weekly", "last month", "")]


def test_a_project_shows_its_open_tasks_open_items_calls_and_what_it_contains(vault: Components) -> None:
    got = _panels(vault, "project/7")
    assert got["Open tasks"] == [("task", "Chart the buoys", "", "open")]
    assert got["Open action items"] == [("action_item", "Send the tide report", "me | overdue by 4 weeks | 5 weeks old", "open")]
    assert got["Recent calls"] == [("conversation", "Harbor weekly", "last month", "")]
    assert got["Contains"] == [("task", "Chart the buoys", "", "Task")]


def test_a_task_shows_the_calls_it_came_from(vault: Components) -> None:
    got = _panels(vault, "task/43")
    assert got["Source calls"] == [("conversation", "Harbor weekly", "", "")]


def test_an_overdue_open_item_is_marked_late(vault: Components) -> None:
    entity = run(vault.entity_router.read(ref=_CALL)).model_dump(mode="json", by_alias=True, exclude_none=True)
    (plans,) = _node([{"op": "plan", "entity": entity}])
    panel = next(p for p in plans if p["title"] == "Action items")
    (shaped,) = _node([{"op": "shape", "panel": panel, "entity": entity, "answer": _answer(vault, panel["query"]), "now": _NOW}])
    tones = {r["title"]: r.get("tone") for r in shaped["rows"]}
    assert tones == {"Send the tide report": "late", "Book the pilot boat": None}
