"""Asks — a question from the system to the owner (asks).

One mechanism for every decision only the owner can make. An ask is a vault file, so it
syncs to every device; answering it is an ordinary update; the asker applies the answer
and deletes the ask. `intro` shows the open ones, and a tool result says when a new one
appeared — once, then a reminder at most every 30 minutes.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest
from fastmcp import Client

from a2kay.core.sensitivity import FULL
from a2kay.core.typed_errors import ValidationFailedError
from a2kay.core.uri import ref as entity_ref
from a2kay.core.write_scope import WriteScope
from a2kay.routers.entity import EntityRouter
from a2kay.routers.meta import MetaRouter
from a2kay.services.asks import ASK_KIND, AskNotices, open_asks
from a2kay.services.search.index import SearchStore
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault


def _entity(v: Vault) -> EntityRouter:
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")


def _ask(entity: EntityRouter, title: str, **fields: Any) -> str:
    """The new ask's ref."""
    return run(entity.create(type_=ASK_KIND, title=title, fields={"asked_by": "test", **fields})).ref


def _answer(entity: EntityRouter, ref: str, answer: str) -> None:
    version = run(entity.read(ref=ref)).meta.version
    run(entity.update(ref=ref, version=version, fields={"answer": answer}))


# --- the kind ------------------------------------------------------------------


def test_an_answer_is_an_ordinary_update_limited_to_the_options(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = _entity(v)
    ref = _ask(entity, "Does the offer back the claim?", options=["accept", "reject"])

    _answer(entity, ref, "reject")

    assert run(entity.read(ref=ref)).fields["answer"] == "reject"
    with pytest.raises(ValidationFailedError, match="not_an_option"):
        _answer(entity, ref, "maybe")


def test_an_ask_without_options_takes_any_answer(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = _entity(v)
    ref = _ask(entity, "What is scan.pdf?")

    _answer(entity, ref, "[[project/7]]")

    assert run(entity.read(ref=ref)).fields["answer"] == "[[project/7]]"


def test_an_ask_is_stored_under_asks(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = _entity(v)
    ref = _ask(entity, "What is scan.pdf?")
    id_ = ref.rpartition("/")[2]

    # Where it is stored is the operator's question (`admin locate`), never the wire's.
    assert entity._store.locate(entity_ref(ASK_KIND, id_)) == f"Asks/{int(id_):03}-what-is-scan-pdf.md"


@pytest.mark.model
def test_asks_are_not_knowledge(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = _entity(v)
    _ask(entity, "Is Acme the client of the Zorptastic rollout?")
    run(entity.create(type_="company", id_="1", title="Zorptastic Acme"))
    store = SearchStore.open(tmp_path / "search.sqlite")
    store.build(v.layout.vault_root, v.ontology.schemas)

    types = {store.chunk(cid)["type_"] for cid, _ in store.lex("Zorptastic", 20, visibility=FULL)}  # type: ignore[index]

    assert types == {"company"}
    store.close()


# --- intro ---------------------------------------------------------------------


def _meta(v: Vault) -> MetaRouter:
    return MetaRouter(layout=v.layout, ontology=v.ontology, graph=v.graph, write_scope=WriteScope())


def test_intro_counts_open_asks_at_l0_and_lists_them_at_l1(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = _entity(v)
    # A link names an entity that exists (write-values-fit-their-field).
    run(entity.create(type_="project", id_="7", title="Acme Rollout", body="Notes.\n"))
    for q in ("First?", "Second?", "Third?"):
        _ask(entity, q, about=["[[project/7]]"])
    answered = _ask(entity, "Answered?")
    _answer(entity, answered, "yes")

    l0 = run(_meta(v).intro(sections=["asks"])).asks
    l1 = run(_meta(v).intro(sections=["asks"], detail=True)).asks

    assert l0 is not None
    assert (l0.total, l0.shown, l0.asks) == (3, 0, [])
    assert l1 is not None
    assert [a.question for a in l1.asks] == ["First?", "Second?", "Third?"]
    assert l1.asks[0].about == ["[[project/7|Acme Rollout]]"]
    assert l1.asks[0].asked_by == "test"


def test_intro_reports_zero_when_nothing_is_asked(tmp_path: Path) -> None:
    v = build_vault(tmp_path)

    section = run(_meta(v).intro(sections=["asks"])).asks

    assert section is not None
    assert section.total == 0


# --- notices -------------------------------------------------------------------


class _Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def test_a_new_ask_is_announced_once(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = _entity(v)
    clock = _Clock()
    notices = AskNotices(graph=v.graph, clock=clock)
    assert notices.line("s1") is None  # nothing open: no reminder

    _ask(entity, "What is scan.pdf?")

    assert notices.line("s1") == "1 new ask: What is scan.pdf?"
    assert notices.line("s1") is None


def test_postponed_asks_do_not_repeat_until_the_reminder_is_due(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = _entity(v)
    for i in range(3):
        _ask(entity, f"Question {i}?")
    clock = _Clock()
    notices = AskNotices(graph=v.graph, clock=clock)

    first = notices.line("s1")
    quiet = [notices.line("s1") for _ in range(10)]
    clock.now += 31 * 60
    later = notices.line("s1")

    assert first == "3 open asks — intro(sections=['asks'], detail=true) lists them"
    assert quiet == [None] * 10
    assert later == first


def test_sessions_are_told_separately(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = _entity(v)
    notices = AskNotices(graph=v.graph, clock=_Clock())
    notices.line("s1")
    notices.line("s2")

    _ask(entity, "What is scan.pdf?")

    assert notices.line("s1") == "1 new ask: What is scan.pdf?"
    assert notices.line("s2") == "1 new ask: What is scan.pdf?"


def test_open_asks_skips_answered_ones(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    entity = _entity(v)
    _ask(entity, "Open?")
    done = _ask(entity, "Done?")
    _answer(entity, done, "x")

    assert [a.question for a in open_asks(v.graph)] == ["Open?"]


def test_a_tool_result_carries_the_notice(tmp_path: Path) -> None:
    from a2kay.mcp.server import fastmcp_server_from_components  # noqa: PLC0415

    c = init_and_build("t", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
    server = fastmcp_server_from_components(c)

    async def scenario() -> tuple[list[str], list[str]]:
        async with Client(server) as client:
            await client.call_tool("intro", {"sections": ["stats"]})
            run_in_thread = await asyncio.to_thread(
                lambda: run(c.entity_router.create(type_=ASK_KIND, title="What is scan.pdf?", fields={"asked_by": "t"}))
            )
            assert run_in_thread.ref
            first = await client.call_tool("intro", {"sections": ["stats"]})
            second = await client.call_tool("intro", {"sections": ["stats"]})
            return [getattr(b, "text", "") for b in first.content], [getattr(b, "text", "") for b in second.content]

    first, second = asyncio.run(scenario())

    assert first[-1] == "1 new ask: What is scan.pdf?"
    assert "new ask" not in second[-1]
