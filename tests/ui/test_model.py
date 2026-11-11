"""The model as the browser receives it (``ui/model.js``): the owner API's reply is *lean* (an empty list or map is left out
of the reply, as for an agent), so a kind with no summary or no children arrives without those keys. The page reads the real
lean reply of a throwaway vault, so it cannot lean on a key the wire drops."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.mcp.server import owner_api
from tests._vault import init_and_build
from tests.ui._node import js_map

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from pathlib import Path

_LISTS = ["parents", "children", "time", "summary", "fields", "incoming"]


async def _ask(call: Callable[[str, dict[str, Any]], Awaitable[tuple[bool, Any]]]) -> tuple[bool, Any]:
    return await call("ontology_ui", {})


@pytest.fixture(scope="module")
def lean(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root: Path = tmp_path_factory.mktemp("model")
    c = init_and_build("kay-demo", vault_root=root / "vault", config_root=root / "config")
    call, _names = owner_api(c)
    failed, reply = asyncio.run(_ask(call))
    assert not failed
    out: dict[str, Any] = reply
    return out


def test_the_wire_really_leaves_empty_lists_out(lean: dict[str, Any]) -> None:
    assert any(key not in kind for kind in lean["kinds"] for key in _LISTS), "if the wire stops dropping empties, drop model.js too"


def test_every_kind_arrives_with_every_list_and_a_storage(lean: dict[str, Any]) -> None:
    kinds = js_map("model.js", "[...m.kindsOf(x).values()]", [lean])[0]
    assert len(kinds) == len(lean["kinds"])
    for kind in kinds:
        assert all(isinstance(kind[key], list) for key in _LISTS), kind["name"]
        assert kind["storage"] in {"file", "inline"}
        assert all(isinstance(f.get("many"), bool) for f in kind["fields"])


def test_the_row_calendar_and_queue_readers_run_over_every_lean_kind(lean: dict[str, Any]) -> None:
    kinds = js_map("model.js", "[...m.kindsOf(x).values()]", [lean])[0]
    specs = js_map("panels.js", "m.fieldsOf(m.rowSpec(x))", kinds)
    assert len(specs) == len(kinds)
    by_name = "new Map(x.map((k) => [k.name, k]))"
    assert js_map("calendar.js", f"m.sources({by_name}).length", [kinds])[0] >= 1
    assert js_map("triage.js", f"m.queues({by_name}).length", [kinds])[0] >= 1


def test_an_entity_page_plans_its_panels_for_every_lean_kind(lean: dict[str, Any]) -> None:
    kinds = js_map("model.js", "[...m.kindsOf(x).values()]", [lean])[0]
    by_name = "new Map(x.kinds.map((k) => [k.name, k]))"
    entities = [{"kinds": kinds, "ref": f"{k['name']}/1"} for k in kinds]
    planned = js_map("panels.js", f"m.plan({{ ref: x.ref, links: [], fields: {{}} }}, {by_name}).length", entities)
    assert len(planned) == len(kinds)
