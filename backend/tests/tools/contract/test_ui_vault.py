"""tools/contract/ui_vault.py: the fictional vault the web UI's real-browser lanes run against (epic a2kay-lsdg, ticket .28).

The serve half (a real server, a browser) is the lane's own run; what is held here is what the lanes rely on: how many
entities, which named ones exist, that ids come from titles, and that the private person is named and never shown."""

from __future__ import annotations

import asyncio
import datetime as dt
import importlib.util
import socket
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import httpx
import pytest

from a2kay.mcp.server import owner_api

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

    from a2kay.app import Components

SCRIPT = Path(__file__).resolve().parents[3] / "tools" / "contract" / "ui_vault.py"
TODAY = dt.date(2026, 6, 15)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ui_vault", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["ui_vault"] = module
    spec.loader.exec_module(module)
    return module


ui_vault = _load()


@pytest.fixture(scope="module")
def seeded(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Components, int]]:
    c, written = ui_vault.seed(tmp_path_factory.mktemp("ui-vault"), TODAY)
    yield c, written
    c.close()


def _read(c: Components, ref: str) -> dict[str, object]:
    return asyncio.run(c.entity_router.read(ref=ref, full=True)).model_dump()


def test_seeds_about_150_entities_of_the_named_kinds(seeded: tuple[Components, int]) -> None:
    c, written = seeded
    assert written == 150
    sources = asyncio.run(c.graph_router.query(type_="source", limit=200))
    assert len(sources.items) == ui_vault.SOURCES


def test_ids_come_from_titles(seeded: tuple[Components, int]) -> None:
    c, _ = seeded
    for ref in (
        "project/anvil-v2",
        "person/robin-vale",
        "person/ada-quill",
        "source/source-001-anvil-notes",
        "source/source-130-anvil-notes",
    ):
        assert _read(c, ref)["ref"] == ref


def test_the_project_has_eight_children_and_a_long_fence_and_word(seeded: tuple[Components, int]) -> None:
    c, _ = seeded
    project = _read(c, "project/anvil-v2")
    assert ui_vault.LONG_WORD in str(project["body"])
    assert ui_vault.FENCE in str(project["body"])
    children = asyncio.run(c.graph_router.contains(type_="project", id_="anvil-v2", transitive=False))
    assert [row["type"] for row in children].count("task") == 8
    tasks = asyncio.run(c.graph_router.query(type_="task", limit=50)).items
    dues = sorted(row.when for row in tasks if row.when)
    assert len(tasks) == 9
    assert dues[0] < TODAY.isoformat() < dues[-1]  # overdue and ahead, relative to the day seeded


def test_wikilinks_landed_on_the_people(seeded: tuple[Components, int]) -> None:
    c, _ = seeded
    assert "[[org/acme|Acme]]" in str(_read(c, "person/robin-vale")["body"])


def test_the_private_person_is_named_and_never_shown(seeded: tuple[Components, int]) -> None:
    c, _ = seeded

    async def ask() -> httpx.Response:
        async def inner(*_: object) -> None:
            return None

        api = await owner_api(c, inner)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://a2kay.test") as http:
            return await http.get("/v1/entity_read", params={"ref": "person/ada-quill"})

    reply = asyncio.run(ask())
    assert reply.status_code == 403
    assert "Private notes" not in reply.text


def test_out_must_be_empty(tmp_path: Path) -> None:
    (tmp_path / "leftover").write_text("x", encoding="utf-8")
    with pytest.raises(SystemExit):
        ui_vault.main(["--out", str(tmp_path)])


def test_free_port_is_one_nobody_holds() -> None:
    port = ui_vault.free_port()
    with socket.socket() as probe:
        probe.bind((ui_vault.LOOPBACK, port))
