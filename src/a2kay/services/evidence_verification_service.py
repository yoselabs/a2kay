"""On-serve evidence matching: a document arrives → what might it prove?

The trigger half of reactive verification (evidence-verification D6). A statement's
``basis`` floors at ``asserted`` until evidence resolves; this is what notices that a
freshly filed document might be that evidence, and queues a proposal for the user.

**Why a service and not a job.** The obvious home was a bootstrap job beside
``project-attachment``, and that is not buildable. Jobs run as loopback *subprocesses*
whose only channel back into a2kay is the spoke ``ctx`` — entity CRUD plus four graph
reads — with no graph store, no search store, and no way to write a sidecar table. DuckDB
is single-writer and the serve process holds the handles, so a job cannot open them
either. ``project-attachment`` works as a job precisely because it needs neither: it reads
files off disk and writes back through ``ctx.update``. Matching needs both stores, so it
belongs in-process, on the same :class:`ChangeEventBus` the job scheduler already
subscribes to.

Two consequences follow and are deliberate: this is **not** spoke-gated (it needs no
spoke) and **not** vault-trust-gated (it executes no vault-supplied code — trust gates the
job sandbox, which is a different risk). It runs whenever ``serve`` runs.

Reactive on create/update so a document is matched while the user is still in context,
with an interval backstop for a missed event or a document that only became matchable once
its projection filled the body.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol

from a2kay.core.typed_errors import NotFoundError
from a2kay.core.uri import parse as parse_uri
from a2kay.services.evidence_matcher import match_evidence

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

    from a2kay.core.events import ChangeEvent, ChangeEventBus
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.evidence_proposals import EvidenceProposalStore
    from a2kay.services.graph_store import GraphReads
    from a2kay.services.search.index import SearchStore

log = logging.getLogger(__name__)

# Backstop cadence. Long on purpose: the reactive path carries the latency-sensitive
# case, and this only exists to catch a missed event or a late projection.
_DEFAULT_TICK_SECONDS = 300.0
# Share of a tick one backstop slice may spend before yielding to the next tick.
_BUDGET_FRACTION = 0.2

# Entities carrying one of these props can be evidence. `strength` is the evidence
# ladder's own marker; `attachments` means the entity holds a real document. Anything
# else — an ordinary note edit — is skipped before any query runs.
_EVIDENCE_PROP = "strength"


class _MatcherComponents(Protocol):
    # Read-only members: `app.Components` is a frozen dataclass, so a read-write
    # protocol member is not satisfied by it (and would make the protocol invariant).
    @property
    def graph(self) -> GraphReads: ...
    @property
    def proposals(self) -> EvidenceProposalStore: ...
    @property
    def search(self) -> SearchStore: ...
    @property
    def events(self) -> ChangeEventBus: ...
    @property
    def entity_store(self) -> EntityStore: ...


class _ServeContextLike(Protocol):
    internal_url: str | None


def _has_attachment(uri: str, store: EntityStore) -> bool:
    """Whether the entity's document records an ``attachments`` list.

    A DOCUMENT read, not a graph read: ``attachments`` is a list of *dicts*, and the
    indexer's generic property extraction deliberately skips nested values, so it never
    reaches ``node_prop``. Deliberately NOT keyed on ``projection_status`` — that is set
    only for projecting kinds, and ``dropped_file`` (the drop-folder case this feature
    exists for) does not project.

    A missing or unreadable entity is not evidence: this runs on every change event and
    on a backstop sweep over a graph that can name a node whose file has since gone.
    """
    try:
        entity = store.get(parse_uri(uri))
    except (NotFoundError, OSError, ValueError):
        return False
    return bool(entity.frontmatter.get("attachments"))


def _is_evidence(uri: str, components: _MatcherComponents) -> bool:
    """Whether ``uri`` could support a statement — cheap, before any matching.

    True when the entity resolves an evidence ``strength`` (its kind's default or its own
    authored value) or carries an attachment. An entity with neither is not a document and
    cannot be proof of anything, so an ordinary note edit does no work.
    """
    if components.graph.props_for(uri).get(_EVIDENCE_PROP):
        return True
    return _has_attachment(uri, components.entity_store)


def match_one(uri: str, components: _MatcherComponents) -> int:
    """Match one arriving entity; return how many proposals were persisted.

    Swallows nothing — the caller decides. Skips non-evidence entities before touching
    the stores, which is what keeps this cheap enough to run on every write.
    """
    if not _is_evidence(uri, components):
        return 0
    persisted = match_evidence(
        evidence_uri=uri,
        graph=components.graph,
        proposals=components.proposals,
        search=components.search,
        now_iso=datetime.now(UTC).isoformat(),
    )
    return len(persisted)


def backstop_sweep(components: _MatcherComponents) -> int:
    """Re-match every evidence entity that has no proposal yet.

    Covers a change event that never arrived and, more usefully, a document whose body
    was empty on arrival and only became text-matchable once its projection ran.
    """
    proposed = 0
    for node in components.graph.all_nodes():
        if node.derived_from is not None:
            continue  # a derived statement node is never itself evidence
        if components.proposals.proposed_evidence_for(node.uri):
            continue  # already considered
        try:
            proposed += match_one(node.uri, components)
        except Exception:
            log.exception("evidence matching failed for %s", node.uri)
    return proposed


class RotatingBackstop:
    """The backstop, swept in time-budgeted slices that rotate through the vault.

    A full sweep is O(documents), and each document's match is real work; over a
    vault the size of K one sweep ran for hours, so the always-on service held a
    core continuously (2026-09-12). Slicing bounds what one tick may spend, and the
    cursor makes the next tick resume past where the last one stopped, so a
    budget never starves the tail of the vault.

    The cursor is in-memory on purpose: it is a fairness device, not state anyone
    reads back, and a restart re-entering at the top costs nothing.
    """

    def __init__(self, components: _MatcherComponents, *, budget_seconds: float | None) -> None:
        self._components = components
        self._budget_seconds = budget_seconds
        self._cursor: str | None = None
        self.visited_uris_for_test: list[str] = []

    def run_once(self) -> int:
        """Sweep one slice; return how many proposals it made."""
        candidates = [n.uri for n in self._components.graph.all_nodes() if n.derived_from is None]
        candidates.sort()
        start = 0
        if self._cursor is not None:
            start = next((i + 1 for i, uri in enumerate(candidates) if uri == self._cursor), 0)
        order = candidates[start:] + candidates[:start]
        started = time.monotonic()
        proposed = 0
        self.visited_uris_for_test = []
        for uri in order:
            if self._components.proposals.proposed_evidence_for(uri):
                continue  # already considered
            self._cursor = uri
            self.visited_uris_for_test.append(uri)
            try:
                proposed += match_one(uri, self._components)
            except Exception:
                log.exception("evidence matching failed for %s", uri)
            if self._budget_seconds is not None and time.monotonic() - started >= self._budget_seconds:
                log.debug("evidence backstop slice hit its budget after %d documents", len(self.visited_uris_for_test))
                break
        return proposed


def make_evidence_matcher_service(
    components: _MatcherComponents,
    *,
    tick_seconds: float = _DEFAULT_TICK_SECONDS,
) -> Callable[[_ServeContextLike], Coroutine[Any, Any, None]]:
    """Build the on-serve evidence-matcher service. Returns ``async def service(ctx)``.

    Subscribes to the change bus for the reactive path, then runs the backstop poll for
    the lifetime of serve. Both paths funnel through :func:`match_one`, so the
    is-this-evidence filter and the cap apply identically either way.
    """

    def _on_change(event: ChangeEvent) -> None:
        if event.op == "deleted":
            return
        try:
            match_one(event.uri, components)
        except Exception:
            # A matching failure must never break the write that triggered it.
            log.exception("evidence matching failed for %s", event.uri)

    async def service(_ctx: _ServeContextLike) -> None:
        # Scoped, as the job scheduler is: a dropped handle leaves the handler attached
        # after cancellation, and a second start on the same bus then matches every
        # event twice.
        #
        # A slice may spend at most a fraction of the tick, so the service is idle
        # most of the wall clock instead of holding a core between ticks.
        backstop = RotatingBackstop(components, budget_seconds=tick_seconds * _BUDGET_FRACTION)
        with components.events.subscribed(_on_change):
            while True:
                try:
                    await asyncio.sleep(tick_seconds)
                    await asyncio.to_thread(backstop.run_once)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("evidence matcher backstop tick failed")

    return service


__all__: list[Any] = ["RotatingBackstop", "backstop_sweep", "make_evidence_matcher_service", "match_one"]
