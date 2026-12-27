"""Tests for GraphRouter — read-only graph queries (graph-index spec)."""

from __future__ import annotations

import asyncio
import sys
import threading
from typing import TYPE_CHECKING

from a2kay.routers.graph import GraphRouter
from a2kay.services.graph.store import GraphStore
from a2kay.services.search.index import SearchStore
from a2kay.services.validation import ValidationService
from a2kay.wire.models import CreateResult, FindPage
from tests._helpers import as_sent, as_str, decider, maps, run
from tests._vault import init_and_build
from tests.conftest import build_vault

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence
    from pathlib import Path

    import pytest

    from a2kay.app import Components
    from a2kay.core.sensitivity import Visibility
    from a2kay.routers.entity import EntityRouter
    from a2kay.services.graph.store import Node


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = v.entity_router()
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router


def test_backlinks_filter_by_origin(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))
    run(entity.create(type_="decision", fields=decider(entity), id_="0001", parent="project/136", title="One", body="Notes.\n"))
    contained = run(graph.backlinks(type_="project", id_="136", origin="contained_in"))
    assert all(e["origin"] == "contained_in" for e in contained)
    assert any("decision" in as_str(e["source_uri"]) or "timeline" in as_str(e["source_uri"]) for e in contained)


def test_a_walk_names_every_node_it_reaches(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="Harbour survey", body="Notes.\n"))
    run(entity.create(type_="decision", fields=decider(entity), id_="0001", parent="project/136", title="Pick the pier", body="Notes.\n"))
    walked = run(graph.walk(type_="project", id_="136"))
    assert walked.titles["kay://entity/project/136"] == "Harbour survey"
    assert set(walked.titles) == set(walked.nodes)
    assert not walked.truncated


def test_a_walk_stops_at_its_limit_and_says_so(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="Harbour survey", body="Notes.\n"))
    for n in range(1, 4):
        run(
            entity.create(type_="decision", fields=decider(entity), id_=f"000{n}", parent="project/136", title=f"Pier {n}", body="Notes.\n")
        )
    walked = run(graph.walk(type_="project", id_="136", limit=2))
    assert len(walked.nodes) == 2
    assert walked.truncated
    assert {edge.source_uri for edge in walked.edges} | {edge.target_uri for edge in walked.edges} <= set(walked.nodes)


def test_broken_refs_carry_fuzzy_suggestions(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = v.entity_router()
    graph = GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)
    run(entity.create(type_="note", title="Globex"))
    # a2kay refuses a write that adds a broken link; a file edited outside it is where one comes from.
    run(entity.create(type_="note", title="Other"))
    (other,) = (p for p in v.root.rglob("*.md") if "title: Other" in p.read_text(encoding="utf-8"))
    other.write_text(other.read_text(encoding="utf-8") + "see [[Globx]] typo\n", encoding="utf-8")
    v.reindex()
    broken = run(graph.broken_refs())
    typo = next((b for b in broken if b["link_text"] == "Globx"), None)
    assert typo is not None
    assert any("globex" in as_str(s["uri"]) for s in maps(typo["suggested_targets"]))


# --- query (lean-mcp-surface D-1): folds list_/contains/backlinks/outgoing ---


# --- transitive containment end-to-end (graph-index D-D) ---------------------


def _seed_register_tree(entity: EntityRouter) -> None:
    """project → register → list_item: an item two levels below the project."""
    run(entity.create(type_="project", id_="134", title="Acme presale", body="Notes.\n"))
    run(entity.create(type_="decision", fields=decider(entity), parent="project/134", title="Scope", body="Notes.\n"))
    run(entity.create(type_="list", parent="project/134", title="Risks", body="Notes.\n"))
    run(entity.create(type_="list_item", parent="list/risks", title="Scope creep", body="Notes.\n"))


# --- a fact past its expiry date (ontology-v2: an assessment's `expires`) -----------


def _setup_with_expiring_notes(tmp_path: Path) -> tuple[EntityRouter, GraphRouter]:
    v = build_vault(tmp_path)
    path = v.layout.ontology_dir / "note.yml"
    path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n  - name: expires\n    type: datetime\n", encoding="utf-8")
    v.ontology.load()
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = v.entity_router()
    return entity, GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)


def test_an_entity_past_its_expires_date_is_reported(tmp_path: Path) -> None:
    entity, graph = _setup_with_expiring_notes(tmp_path)
    run(entity.create(type_="note", title="Old market fact", fields={"expires": "2020-01-01"}))
    run(entity.create(type_="note", title="Fresh fact", fields={"expires": "2999-01-01"}))
    report = run(graph.validate_vault())
    expired = [row for row in report.schema_findings if row.check == "expired"]
    assert len(expired) == 1
    assert "old-market-fact" in expired[0].reason
    assert "2020-01-01" in expired[0].reason
    assert expired[0].severity == "warn"


_FIND_CALLS: list[dict[str, object]] = [
    {"text": "tide tables"},
    {"text": "tide tables", "order": "title"},
    {"text": ["tide tables", "harbor budget"], "limit": 1},
    {"text": "volcano"},
    {"type_": "project"},
    {"type_": "project", "where": {"status": "active"}, "counts": ["status"]},
    {"parent": "/"},
    {"backlinks_of": "Harbor migration"},
    {"queries": [{"text": "quay"}, {"type": "project"}, {"text": "crane budget"}]},
]


def test_find_reads_the_graph_and_the_index_off_the_event_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Thread identity, not timing (a2kay-6x01.48): every sqlite read a find makes — text, structured, ordered, paged,
    batched — runs in a worker thread, so a slow read cannot stall /healthz or a write on the loop."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    for title, body in {
        "Harbor migration": "The tide tables lag.",
        "Quay repairs": "Fix the budget for the quay.",
        "Crane audit": "A budget.",
    }.items():
        run(c.entity_router.create(type_="project", title=title, body=f"## Notes\n{body}\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    while c.search.embed_pending():  # a dense leg to read too
        pass
    on_loop: list[str] = []

    def watch(cls: type, name: str, loop_ident: int) -> None:
        real = getattr(cls, name)

        def checked(self: object, *args: object, **kwargs: object) -> object:
            if threading.get_ident() == loop_ident:
                caller = sys._getframe(1)
                on_loop.append(f"{cls.__name__}.{name} < {caller.f_code.co_name} < {caller.f_back.f_code.co_name if caller.f_back else ''}")
            return real(self, *args, **kwargs)

        monkeypatch.setattr(cls, name, checked)

    async def scenario() -> None:
        loop_ident = threading.get_ident()
        for cls, name in [(GraphStore, "_exec"), (SearchStore, "_rows"), (SearchStore, "_row")]:
            watch(cls, name, loop_ident)
        for call in _FIND_CALLS:
            page = await as_sent(c.graph_router.query, **call)
            cursor = getattr(page, "next_cursor", None)
            if cursor is not None:  # the second page restores the head the first carried
                await as_sent(c.graph_router.query, **{**call, "cursor": cursor})

    run(scenario())
    assert on_loop == []


def test_concurrent_finds_over_a_file_index_answer_as_they_would_one_by_one(tmp_path: Path) -> None:
    """Worker threads share one reader connection (a2kay-6x01.48): two statements interleaved on it return another
    query's rows or a bad-parameter error. Sixteen finds at once must equal the same finds in turn."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    assert c.search.path is not None  # a file index: it has a reader connection of its own
    for i in range(5):
        run(c.entity_router.create(type_="project", title=f"Harbor {i} tide", body=f"## Notes\nseed {i} tide tables quay budget\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    while c.search.embed_pending():
        pass
    one_each: list[dict[str, object]] = [
        {"text": "tide tables quay"},
        {"text": "harbor budget", "limit": 5},
        {"type_": "project"},
        {"text": "seed 7"},
    ]
    asks = one_each * 4

    async def together() -> list[object]:
        return list(await asyncio.gather(*(as_sent(c.graph_router.query, **ask) for ask in asks)))

    async def in_turn() -> list[object]:
        return [await as_sent(c.graph_router.query, **ask) for ask in asks]

    expected = run(in_turn())
    for _ in range(10):
        assert run(together()) == expected


async def _finder(c: Components, stop: asyncio.Event, failures: list[str]) -> None:
    while not stop.is_set():
        try:
            listed = await c.graph_router.query(type_="project", limit=100)
            assert isinstance(listed, FindPage)
            if len(listed.items) != listed.total:
                failures.append(f"list page: {len(listed.items)} rows of {listed.total}")
            _ = await c.graph_router.query(text="tide tables quay", limit=10)
            _ = await c.graph_router.query(queries=[{"text": "container"}, {"type": "list"}])
        except Exception as exc:  # noqa: BLE001 — any failure is the finding
            failures.append(f"{type(exc).__name__}: {exc}")
        await asyncio.sleep(0)


async def _total(c: Components, **ask: object) -> int:
    page = await as_sent(c.graph_router.query, **ask)
    assert isinstance(page, FindPage)
    return page.total


async def _write_and_look(c: Components, i: int, failures: list[str]) -> None:
    """One container, its batch-created children, a batch rename and a batch delete: each seen whole by the next find."""
    made = await c.entity_router.create(type_="project", title=f"Pzz{i} container", body="## Notes\ncontainer body\n")
    items: list[dict[str, object]] = [
        {"type": "list", "title": f"Czz{i}x{j} child", "parent": made.ref, "body": "## Notes\nchild body\n"} for j in range(3)
    ]
    kids = [r for r in (await c.entity_router.create(items=items)).results if isinstance(r, CreateResult)]
    checks = [("children after create(items)", await _total(c, parent=made.ref), 3)]
    rename: dict[str, object] = {"ref": kids[0].ref, "version": kids[0].version, "title": f"Renamed{i}x0 child"}
    _ = await c.entity_router.update(items=[rename])
    checks.append(("renamed child found", min(await _total(c, text=f"Renamed{i}x0"), 1), 1))
    _ = await c.entity_router.delete(items=[{"ref": kids[1].ref}])
    checks.append(("children after delete(items)", await _total(c, parent=made.ref), 2))
    checks.append(("deleted child found", await _total(c, text=f"Czz{i}x1"), 0))
    failures.extend(f"{i}: {what}: {got}, expected {want}" for what, got, want in checks if got != want)


def test_finds_beside_batch_writes_never_fail_and_see_each_write_whole(tmp_path: Path) -> None:
    """Four finders run while a writer creates a container, batch-creates, batch-updates and batch-deletes its children
    (a2kay-6x01.48). No find fails; a list page agrees with its own total; and after each awaited write the next find
    sees all of it — the children under their parent, a renamed one by its new title, a deleted one nowhere."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    for i in range(8):
        run(c.entity_router.create(type_="project", title=f"Seed {i} harbor", body=f"## Notes\nseed {i} tide tables quay\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    failures: list[str] = []

    async def scenario() -> None:
        stop = asyncio.Event()
        finders = [asyncio.create_task(_finder(c, stop, failures)) for _ in range(4)]
        try:
            for i in range(4):
                await _write_and_look(c, i, failures)
        finally:
            stop.set()
            _ = await asyncio.gather(*finders)

    run(scenario())
    assert failures == []


def test_repeated_runs_do_not_leave_a_reader_connection_per_dead_thread(tmp_path: Path) -> None:
    """Each asyncio.run has fresh worker threads (a job's ctx runs one per call), and a thread's reader connection
    dies with it (a2kay-6x01.48): the count of open readers stays bounded, so file descriptors do too."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    run(c.entity_router.create(type_="project", title="Harbor tide", body="## Notes\ntide tables quay\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    for _ in range(60):
        run(c.graph_router.query(text="tide tables"))
    assert c.search.open_readers() <= 8


def test_a_match_deleted_between_a_finds_hops_is_no_row_and_no_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A find is several hops, so a write can land between them (a2kay-6x01.48): the page never counts more than it
    can show. Its total is clamped to the matches whose rows were still there when the rows were read."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    for i in range(3):
        run(c.entity_router.create(type_="project", title=f"Harbor tide {i}", body="## Notes\ntide tables quay\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    whole = run(c.graph_router.query(text="tide tables"))
    assert whole.total == len(whole.items) == 3
    real = GraphStore.nodes_at_uris
    asked: list[int] = []

    def vanishing(self: GraphStore, uris: Sequence[str], *, visibility: Visibility) -> list[Node]:
        found = real(self, uris, visibility=visibility)
        # Every lookup after a find's first is a later hop: one match is gone by then.
        asked.append(len(found))
        return found[1:] if len(asked) > 1 and found else found

    monkeypatch.setattr(GraphStore, "nodes_at_uris", vanishing)
    page = run(c.graph_router.query(text="tide tables"))
    assert len(page.items) < 3
    assert page.total == len(page.items)


def test_a_text_find_costs_few_thread_hops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every hop to a worker thread waits on the scheduler (a2kay-6x01.48), so a find merges its reads: a text find
    takes at most five, a structured one at most two."""
    import a2kay.routers.graph as graph_mod  # noqa: PLC0415
    import a2kay.services.search.retrieval as retrieval_mod  # noqa: PLC0415

    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    run(c.entity_router.create(type_="project", title="Harbor tide", body="## Notes\ntide tables quay\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    hops: list[int] = []

    def counting(real: Callable[..., Awaitable[object]]) -> Callable[..., Awaitable[object]]:
        async def hop(fn: object, *a: object, **k: object) -> object:
            hops.append(1)
            return await real(fn, *a, **k)

        return hop

    for mod in (graph_mod, retrieval_mod):
        monkeypatch.setattr(mod, "to_thread_joined", counting(mod.to_thread_joined))
    run(c.graph_router.query(text="tide tables"))
    assert len(hops) <= 5
    hops.clear()
    run(c.graph_router.query(type_="project"))
    assert len(hops) <= 2


def test_a_walk_leaves_the_event_loop_free_while_it_reads(tmp_path: Path) -> None:
    """A slow walk must not freeze the daemon: other requests run beside it, on the same loop."""
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="Harbour survey", body="Notes.\n"))
    loop_ran = threading.Event()
    real = graph._graph.outgoing

    def slow(uri: str) -> object:
        assert loop_ran.wait(5), "the walk held the event loop: nothing else could run"
        return real(uri)

    graph._graph.outgoing = slow  # type: ignore[method-assign] — a read that waits on the loop

    async def both() -> None:
        async def other() -> None:
            await asyncio.sleep(0.05)
            loop_ran.set()

        await asyncio.gather(graph.walk(type_="project", id_="136"), other())

    run(both())
    assert loop_ran.is_set()


def test_activity_counts_kinds_and_what_happened_when_without_naming_a_kind(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="Harbour survey", body="Notes.\n"))
    run(entity.create(type_="project", id_="137", title="Pier plan", body="Notes.\n"))
    seen = run(graph.activity())
    assert seen.kinds["project"] == 2
    assert sum(counts.get("project", 0) for counts in seen.days.values()) == 2  # both happened today, by their created time
    assert sum(counts.get("project", 0) for counts in seen.months.values()) == 2


def test_kind_links_count_references_between_kinds_without_naming_a_kind(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="Harbour survey", body="Notes.\n"))
    run(entity.create(type_="project", id_="137", title="Pier plan", body="Follows [[project/136]].\n"))
    seen = run(graph.kind_links())
    assert [(link.source, link.target, link.count) for link in seen.links] == [("project", "project", 1)]


def test_overview_answers_a_walk_shaped_graph_of_the_most_linked_entities_and_is_capped(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="Harbour survey", body="Notes.\n"))
    run(entity.create(type_="project", id_="137", title="Pier plan", body="Follows [[project/136]].\n"))
    run(entity.create(type_="project", id_="138", title="Quay plan", body="Follows [[project/136]].\n"))
    seen = run(graph.overview(min_degree=1))
    assert seen.nodes[0] == "kay://entity/project/136"  # the most linked first
    assert seen.titles["kay://entity/project/136"] == "Harbour survey"
    assert {(e.source_uri, e.target_uri) for e in seen.edges} == {
        ("kay://entity/project/137", "kay://entity/project/136"),
        ("kay://entity/project/138", "kay://entity/project/136"),
    }
    assert seen.truncated is False
    assert set(seen.dates) <= set(seen.nodes)  # a day for each entity that has one, so a page can reveal them in time order
    capped = run(graph.overview(min_degree=1, limit=1))
    assert capped.nodes == ["kay://entity/project/136"] and capped.truncated is True
    assert run(graph.overview(kinds=["person"], min_degree=1)).nodes == []


def test_kind_links_say_how_many_entities_of_each_kind_have_no_link_and_show_the_vault_as_of_a_day(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", title="Harbour survey", body="Notes.\n"))
    run(entity.create(type_="project", id_="137", title="Pier plan", body="Follows [[project/136]].\n"))
    run(entity.create(type_="note", id_="n1", title="Stray thought", body="Nothing links here.\n"))
    seen = run(graph.kind_links())
    assert seen.alone == {"note": 1}
    assert run(graph.kind_links(until="2000-01-01")).links == []  # before any of it
