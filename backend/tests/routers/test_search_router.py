"""SearchRouter end-to-end through build_components (lazy build, reindex, surface)."""

from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING, Any

from a2kay.services.graph_store import GraphStore
from a2kay.services.search import embed
from a2kay.services.search.index import SearchStore
from a2kay.verb_derivation import derive_descriptors
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from a2kay.app import Components


def _vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    proj = v / "Projects" / "007-rate-limiter"
    proj.mkdir(parents=True)
    (proj / "README.md").write_text(
        "---\nkind: project\ntitle: Rate Limiter\n---\n# Rate Limiter\n"
        "The token bucket algorithm handles burst traffic by refilling tokens at a fixed rate.\n",
        encoding="utf-8",
    )
    return v


def _components(tmp_path: Path) -> Components:
    return init_and_build("t", vault_root=_vault(tmp_path), config_root=tmp_path / "cfg", plugin="numbered")


def test_search_is_off_mcp_and_on_the_spoke_as_search_search(tmp_path: Path) -> None:
    c = _components(tmp_path)
    descriptors = derive_descriptors(c.search_router)
    assert len(descriptors) == 1
    d = descriptors[0]
    assert d.name == "search_search", f"expected the spoke name, got {d.name}"
    assert "mcp" not in d.expose
    assert "api" in d.expose


def test_router_count_respects_cap(tmp_path: Path) -> None:
    c = _components(tmp_path)
    slugs = {router.slug for router in c.routers}
    assert "search" in slugs
    assert len(slugs) <= 6  # ADR 0015/0023 top-level router cap


def test_lazy_build_then_search_returns_canonical_hit(tmp_path: Path) -> None:
    c = _components(tmp_path)
    res = asyncio.run(c.search_router.search(query="token bucket burst traffic"))
    assert res.items, "expected hits from lazy-built index"
    top = res.items[0]
    assert top.ref == "project/7"


def test_search_reads_the_index_and_the_graph_off_the_event_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Thread identity, not timing (a2kay-6x01.48): the ranking reads of `search` run in a worker thread."""
    c = _components(tmp_path)
    asyncio.run(c.search_router.search(query="anything"))  # lazy build, outside the watch
    on_loop: list[str] = []

    def watch(cls: type, name: str, loop_ident: int) -> None:
        real = getattr(cls, name)

        def checked(self: Any, *args: Any, **kwargs: Any) -> Any:
            if threading.get_ident() == loop_ident:
                on_loop.append(f"{cls.__name__}.{name}")
            return real(self, *args, **kwargs)

        monkeypatch.setattr(cls, name, checked)

    async def scenario() -> None:
        for cls, name in [(GraphStore, "_exec"), (SearchStore, "_rows"), (SearchStore, "_row")]:
            watch(cls, name, threading.get_ident())
        for mode in ("hybrid", "lex"):
            _ = await c.search_router.search(query="token bucket burst traffic", mode=mode)

    asyncio.run(scenario())
    assert on_loop == []


def test_reindex_makes_new_content_searchable(tmp_path: Path) -> None:
    c = _components(tmp_path)
    vault = c.layout.vault_root
    # build the index once (lazy)
    asyncio.run(c.search_router.search(query="anything"))

    # add a new doc the index has not seen
    new = vault / "Projects" / "008-quasar-telemetry"
    new.mkdir(parents=True)
    (new / "README.md").write_text(
        "---\nkind: project\nid: 8\ntitle: Quasar Telemetry\n---\n# Quasar Telemetry\n"
        "Distributed tracing spans with the qzxw marker for correlation.\n",
        encoding="utf-8",
    )
    asyncio.run(c.admin_router.reindex())

    res = asyncio.run(c.search_router.search(query="qzxw distributed tracing spans"))
    assert any(h.ref == "project/8" for h in res.items)


def test_create_is_immediately_searchable_without_manual_reindex(tmp_path: Path) -> None:
    c = _components(tmp_path)
    asyncio.run(c.search_router.search(query="warm the index"))  # lazy-build once

    asyncio.run(
        c.entity_router.create(
            type_="project",
            id_="11",
            title="Zephyr",
            body="# Zephyr\nThe flonkulator subsystem coordinates blarnblock scheduling.\n",
        )
    )
    res = asyncio.run(c.search_router.search(query="flonkulator blarnblock scheduling"))
    assert any(h.ref == "project/11" for h in res.items)


def test_delete_removes_from_search(tmp_path: Path) -> None:
    c = _components(tmp_path)
    asyncio.run(
        c.entity_router.create(
            type_="project",
            id_="12",
            title="Gone",
            body="# Gone\nThe quizzaxis marker should disappear after delete.\n",
        )
    )
    before = asyncio.run(c.search_router.search(query="quizzaxis marker")).items
    assert any(h.ref == "project/12" for h in before)
    asyncio.run(c.entity_router.delete(ref="project/12", force=True))
    after = asyncio.run(c.search_router.search(query="quizzaxis marker")).items
    # the deleted entity's own file (README) is gone from search (its orphaned
    # timeline companion may linger — that is a2kay's delete semantics, not search's).
    assert not any(h.ref == "project/12" for h in after)


# --- search-matches: tiers on the wire -----------------------------------------


def _research(c: Components, id_: str, title: str, body: str, aliases: list[str] | None = None) -> None:
    fields: dict[str, object] = {}
    if aliases:
        fields["aliases"] = aliases
    asyncio.run(c.entity_router.create(type_="research", id_=id_, title=title, fields=fields, body=body))


def _refuse(_text: str) -> list[float]:
    msg = "an identifier-only query must not embed"
    raise AssertionError(msg)


def test_an_alias_is_a_name_hit_ahead_of_text_hits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    _research(c, "326", "Agent skills packaging", "# Survey\nPackaging notes.\n", aliases=["R189"])
    _research(c, "189", "Vector stores compared", "# Engines\nThree engines.\n")  # the renumbering decoy
    _research(c, "400", "Follow-ups", "# Notes\nSee R189 for the survey.\n")
    monkeypatch.setattr(embed, "embed_query", _refuse)

    page = asyncio.run(c.search_router.search(query="r189"))

    assert [(h.ref, h.match) for h in page.items] == [
        ("research/326", "name"),
        ("research/400", "text"),
    ]
    assert page.total == 2


def test_a_ref_is_a_name_hit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    _research(c, "189", "Vector stores compared", "# Engines\nThree engines.\n")
    monkeypatch.setattr(embed, "embed_query", _refuse)

    page = asyncio.run(c.search_router.search(query="research/189"))

    assert [(h.ref, h.match) for h in page.items] == [("research/189", "name")]


def test_the_name_tier_honours_kinds(tmp_path: Path) -> None:
    c = _components(tmp_path)
    _research(c, "326", "Agent skills packaging", "# Survey\nPackaging notes.\n", aliases=["R189"])

    page = asyncio.run(c.search_router.search(query="R189", kinds=["project"]))

    assert page.items == []
    assert page.total == 0


def test_hits_carry_match_and_hits_on_the_wire(tmp_path: Path) -> None:
    c = _components(tmp_path)
    page = asyncio.run(c.search_router.search(query="token bucket"))
    assert page.items[0].match == "text"
    assert page.items[0].hits is not None
