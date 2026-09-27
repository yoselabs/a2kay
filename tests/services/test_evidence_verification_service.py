"""The on-serve evidence matcher (evidence-verification D6, revised).

This is a **service, not a job** — the design's original plan. Jobs run as loopback
subprocesses whose only channel back is the spoke `ctx` (entity CRUD + four graph reads),
and DuckDB is single-writer held by serve, so a job can reach neither the graph store nor
the search store nor a sidecar table. Matching needs all three, so it lives in-process on
the same `ChangeEventBus` the job scheduler already consumes.

The filter matters as much as the matching: an ordinary note edit fires a change event
too, and must cost nothing.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from fastmcp import Client

import a2kay.serve as serve_mod
from a2kay.app import build_components
from a2kay.core.events import ChangeEvent, ChangeEventBus
from a2kay.serve import build_serve_server
from a2kay.services.evidence_proposals import EvidenceProposalStore
from a2kay.services.evidence_verification_service import (
    RotatingBackstop,
    backstop_sweep,
    make_evidence_matcher_service,
    match_one,
)
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.graph_indexer import index_vault
from a2kay.services.search.index import SearchStore
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.validation import ValidationService


class _World:
    def __init__(
        self,
        layout: VaultLayout,
        graph: GraphStore,
        ontology: OntologyStore,
        validation: ValidationService,
    ) -> None:
        self.layout = layout
        self.graph = graph
        self.proposals = EvidenceProposalStore(graph.connection())
        self.ontology = ontology
        self._search: SearchStore | None = None
        self.events = ChangeEventBus()
        self.entity_store = VaultEntityStore(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph)

    def write(self, rel: str, text: str) -> Path:
        p = self.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def reindex(self) -> None:
        index_vault(self.layout.vault_root, self.ontology.schemas, self.graph)

    @property
    def search(self) -> SearchStore:
        """Opened on first read, built by :meth:`build_search`.

        Not `SearchStore | None`: `_MatcherComponents.search` is not optional, and a
        double looser than the thing it stands in for is a double that cannot catch the
        mismatch it exists to catch. The store opens empty, which is what every test
        that never calls `build_search` was relying on.
        """
        if self._search is None:
            self._search = SearchStore.open(self.layout.search_db)
        return self._search

    def build_search(self) -> None:
        self.search.build(self.layout.vault_root, self.ontology.schemas)

    def pending(self) -> int:
        return self.proposals.pending_count()


def _world(tmp_path: Path) -> _World:
    v = build_vault(tmp_path)
    layout, ontology = v.layout, v.ontology
    return _World(layout, v.graph, ontology, v.validation())


def _subject_with_statement(w: _World) -> None:
    w.write(
        "Projects/136-a2kay/README.md",
        "---\ntype: project\nid: '136'\ntitle: a2kay\nstatements:\n  - content: Robin's employer is Acme\n---\nbody\n",
    )


# --- the is-this-evidence filter ---------------------------------------------


def test_an_entity_with_an_evidence_strength_is_matched(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.write(
        "Sources/acme-contract.md",
        "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nSee [[a2kay]].\n",
    )
    w.reindex()
    assert match_one("kay://entity/source/acme", w) == 1
    assert w.pending() == 1


def test_an_entity_carrying_an_attachment_is_matched(tmp_path: Path) -> None:
    """The drop-folder case: an dropped_file has no `strength`, only bytes.

    This is why the filter cannot key on `projection_status` — `dropped_file` does not
    project, so that check would skip the very entities the feature exists for.
    """
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.write(
        "Projects/136-a2kay/artifacts/scan.md",
        "---\ntype: artifact\nid: scan\ntitle: Scan\nparent: '136'\n"
        "attachments:\n  - name: scan.pdf\n    media_type: application/pdf\n    size: 3\n    role: source\n---\n",
    )
    w.reindex()
    assert match_one("kay://entity/artifact/scan", w) == 1


def test_an_ordinary_note_is_skipped(tmp_path: Path) -> None:
    """No strength, no attachment — not a document, so it cannot prove anything."""
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.write("Notes/thought.md", "---\ntype: note\nid: thought\ntitle: Thought\n---\nSee [[a2kay]].\n")
    w.reindex()
    assert match_one("kay://entity/note/thought", w) == 0
    assert w.pending() == 0


# --- the reactive path -------------------------------------------------------


def _drive_service(w: _World, event: ChangeEvent) -> None:
    """Start the service (subscribing it), publish, then cancel — no backstop tick."""

    async def _run() -> None:
        service = make_evidence_matcher_service(w, tick_seconds=3600)
        task = asyncio.create_task(service(SimpleNamespace(internal_url=None)))
        await asyncio.sleep(0)  # let it subscribe
        w.events.publish(event)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(_run())


def test_a_cancelled_service_stops_listening(tmp_path: Path) -> None:
    """The service releases its bus subscription when it stops.

    `ChangeEventBus.subscribe` returns an unsubscribe callable; the job scheduler
    holds and calls its one. This service dropped it, so every restart — or a second
    serve context in one process, or two tests sharing a bus — left the previous
    handler attached and matched each change event once per stale subscription.
    """
    w = _world(tmp_path)
    matched: list[str] = []

    async def _run() -> None:
        service = make_evidence_matcher_service(w, tick_seconds=3600)
        for _ in range(3):
            task = asyncio.create_task(service(SimpleNamespace(internal_url=None)))
            await asyncio.sleep(0)  # let it subscribe
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        # Three starts and three stops leave nothing behind.
        w.events.subscribe(lambda e: matched.append(e.uri))
        w.events.publish(_event("kay://entity/note/probe"))

    asyncio.run(_run())
    assert len(w.events._subscribers) == 1, "the service left a subscription attached after being cancelled"
    assert matched == ["kay://entity/note/probe"]


def _event(uri: str, op: str = "created") -> ChangeEvent:
    type_, id_ = uri.rsplit("/", 2)[-2:]
    return ChangeEvent(type_=type_, id=id_, uri=uri, op=op, instance="kay-test", at=datetime.now(UTC))  # type: ignore[arg-type]


def test_a_change_event_triggers_matching(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.write(
        "Sources/acme-contract.md",
        "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nSee [[a2kay]].\n",
    )
    w.reindex()

    _drive_service(w, _event("kay://entity/source/acme"))
    assert w.pending() == 1


def test_a_delete_event_does_not_match(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.write(
        "Sources/acme-contract.md",
        "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nSee [[a2kay]].\n",
    )
    w.reindex()

    _drive_service(w, _event("kay://entity/source/acme", op="deleted"))
    assert w.pending() == 0


def test_a_matching_failure_never_escapes_to_the_writer(tmp_path: Path) -> None:
    """A broken graph must not break the write that triggered the event."""
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.reindex()
    w.graph.close()  # any store call now raises

    _drive_service(w, _event("kay://entity/source/ghost"))  # must not propagate


# --- the backstop ------------------------------------------------------------


def test_the_backstop_matches_what_the_reactive_path_missed(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.write(
        "Sources/acme-contract.md",
        "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nSee [[a2kay]].\n",
    )
    w.reindex()  # no event was ever published

    assert backstop_sweep(w) == 1
    assert w.pending() == 1


def test_the_backstop_re_matches_once_a_body_fills_in(tmp_path: Path) -> None:
    """A document that matched nothing while empty becomes matchable after projection."""
    w = _world(tmp_path)
    _subject_with_statement(
        w,
    )
    w.write(
        "Projects/200-other/README.md",
        "---\ntype: project\nid: '200'\ntitle: other\nstatements:\n  - content: Zarquon retention clause applies\n---\nbody\n",
    )
    # An unlinked document with an empty body: nothing structural, nothing textual.
    w.write("Sources/dropped-file.md", "---\ntype: source\nid: dropped\ntitle: Dropped\n---\n")
    w.reindex()
    w.build_search()
    assert backstop_sweep(w) == 0

    # Projection fills the body; now the search pass can see it.
    w.write(
        "Sources/dropped-file.md",
        "---\ntype: source\nid: dropped\ntitle: Dropped\n---\nThis agreement contains a Zarquon retention clause.\n",
    )
    w.reindex()
    w.build_search()
    assert backstop_sweep(w) == 1


def test_the_backstop_skips_already_considered_documents(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.write(
        "Sources/acme-contract.md",
        "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nSee [[a2kay]].\n",
    )
    w.reindex()
    assert backstop_sweep(w) == 1
    assert backstop_sweep(w) == 0, "a second sweep must not re-propose"
    assert w.pending() == 1


def test_the_backstop_never_treats_a_statement_node_as_evidence(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.reindex()
    assert [n.type for n in w.graph.all_nodes() if n.derived_from], "fixture must have a derived statement node"
    assert backstop_sweep(w) == 0


# --- serve wiring ------------------------------------------------------------


def test_serve_registers_the_matcher_alongside_the_other_services(tmp_path: Path) -> None:
    """Invariant D: it must be in the service tuple, so the lifespan cancels it
    before the DuckDB handles close."""
    c: Any = build_components("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    events: list[str] = []

    async def _probe(_ctx: Any) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            events.append("stopped")
            raise

    original = serve_mod.make_evidence_matcher_service
    serve_mod.make_evidence_matcher_service = lambda _c: _probe  # type: ignore[assignment]
    try:
        server = build_serve_server(c)

        async def _session() -> None:
            async with Client(server):
                pass

        asyncio.run(_session())
    finally:
        serve_mod.make_evidence_matcher_service = original

    assert events == ["stopped"], "the matcher service must be started and cancelled by the lifespan"


# --- the bounded backstop ----------------------------------------------------


def test_a_budgeted_backstop_stops_early_and_resumes_where_it_stopped(tmp_path: Path) -> None:
    """A full sweep is O(documents); on a real vault it ran for hours and held a core.

    The service therefore sweeps in time-budgeted slices that rotate through the
    vault, so one tick can never occupy the CPU indefinitely and no document is
    starved — the cursor carries over to the next tick.
    """
    w = _world(tmp_path)
    _subject_with_statement(w)
    for i in range(6):
        w.write(
            f"Sources/doc-{i}.md",
            f"---\ntype: source\nid: d{i}\ntitle: Doc {i}\nstrength: documented\n---\nbody {i}\n",
        )
    w.reindex()

    backstop = RotatingBackstop(w, budget_seconds=0.0)  # every slice exhausts immediately
    first = backstop.visited_uris_for_test
    backstop.run_once()
    assert backstop.visited_uris_for_test != first, "a zero budget must still make progress"
    seen_after_one = set(backstop.visited_uris_for_test)
    assert len(seen_after_one) == 1, "a zero budget visits exactly one document per tick"

    backstop.run_once()
    assert len(set(backstop.visited_uris_for_test)) == 1
    assert set(backstop.visited_uris_for_test) != seen_after_one, "the next tick resumes past the first"


def test_an_unbudgeted_backstop_still_covers_everything(tmp_path: Path) -> None:
    w = _world(tmp_path)
    _subject_with_statement(w)
    w.write(
        "Sources/acme-contract.md",
        "---\ntype: source\nid: acme\ntitle: Acme contract\nstrength: documented\n---\nSee [[a2kay]].\n",
    )
    w.reindex()
    assert RotatingBackstop(w, budget_seconds=None).run_once() == 1
