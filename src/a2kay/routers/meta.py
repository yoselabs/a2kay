"""MetaRouter — the discovery handshake (ADR 0015).

A cold agent calls ``intro`` first to learn the knowledge base's shape:
its ontology, ID/path conventions, who the user is, what is active, and what
skills exist. ``intro`` assembles an IMA-style manifest from existing sources
only (no mutation) under progressive-disclosure token tiers — L0 (~400 tok,
default) head-truncates prose and caps entity lists; L1 (``detail=True``)
expands. Deeper detail comes from follow-up CRUD/graph verbs, not ``intro``.

This is the 5th top-level router (≤6 cap from spike S5).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import a2kay
from a2kay.core.document import Document
from a2kay.core.write_scope import WriteScope
from a2kay.routers import _base as verb
from a2kay.services import discovery
from a2kay.services.audit_middleware import audited
from a2kay.services.evidence_proposals import EvidenceProposalStore
from a2kay.services.files.documents import write_document
from a2kay.wire.models import ContextOverlayResult, FeedbackResult, IntroResult, ProfileSuggestResult

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.services.feedback_store import FeedbackStore
    from a2kay.services.graph_store import GraphReads, GraphStore
    from a2kay.services.ontology_store import OntologyStore

_ALL_SECTIONS = (
    "copilot",
    "user",
    "memory",
    "skills",
    "ontology",
    "where_to_look",
    "stats",
    "sync",
    "constitution",
    "inbox",
    "verification",
)

# CLI-only operator surface (lean-mcp-surface): specialized profile tooling stays
# off the agent MCP surface.
_CLI: tuple[str, ...] = ("cli",)

# CLI + internal-spoke surface: off the agent MCP surface (the freeze pins MCP only),
# but kept on the HTTP ``api`` surface so loopback jobs (ADR-0029) can write the
# context overlay over the internal spoke (only LISTED-on-api verbs are mounted
# there — no hidden-route mode yet).
_SPOKE: tuple[str, ...] = ("cli", "api")


class MetaRouter(verb.Router):
    slug = "meta"

    def __init__(
        self,
        *,
        layout: VaultLayout,
        ontology: OntologyStore,
        graph: GraphStore,
        write_scope: WriteScope | None = None,
        feedback: FeedbackStore | None = None,
        proposals: EvidenceProposalStore | None = None,
    ) -> None:
        super().__init__()
        self._layout = layout
        self._ontology = ontology
        self._graph: GraphReads = graph  # reads only (architecture review 4)
        # Evidence proposals keep their own table in the graph file (evidence-verification
        # D1); the store over it is built by `app` and passed in (architecture review 4).
        self._proposals = proposals or EvidenceProposalStore(graph.connection())
        # The shared write scope (one per serve process, also held by the entity store) so
        # the overlay and feedback writes serialize with entity writes and are committed.
        self._write_scope = write_scope or WriteScope()
        # The friction sink (feedback-loop). Optional so unit tests that don't
        # exercise feedback can omit it; app wiring always injects it.
        self._feedback = feedback

    @verb.read()
    @audited("meta.intro")
    async def intro(
        self,
        *,
        sections: list[str] | None = None,
        detail: bool = False,
        max_entities_per_section: int = 5,
    ) -> IntroResult:
        """Call this FIRST to orient in this knowledge base.

        Returns a compact manifest: the ontology type menu (each registered type
        paired with its ``when_to_use`` trigger, so you route to the right type on
        the first try), where their files live, KB conventions, who the user is,
        recently-touched entities, available skills, and graph stats. Pass
        ``sections=[...]`` to fetch only what you need, ``detail=True`` for fuller
        prose, and follow up with ``ontology.describe`` for a type's fields and the
        ``entity``/``graph`` verbs for anything deeper.
        """
        wanted = set(sections) if sections is not None else set(_ALL_SECTIONS)
        cap = max_entities_per_section

        result = IntroResult()
        if "copilot" in wanted:
            result.copilot = discovery.copilot_section(self._layout, detail=detail)
        if "user" in wanted:
            result.user = discovery.user_section(self._layout, self._ontology.schemas, detail=detail)
        if "memory" in wanted:
            result.memory = discovery.memory_section(self._layout, self._graph, max_entities=cap, detail=detail)
        if "skills" in wanted:
            result.skills = discovery.skills_section(self._layout, max_entities=cap)
        if "ontology" in wanted:
            result.ontology = discovery.ontology_section(self._ontology, detail=detail)
        # `where_to_look` leaves the DEFAULT manifest — each type's location now rides
        # on its `ontology` line, and two arrays enumerating the same 18 names was 1036
        # chars of duplication (lean-l0-ontology D2). It is still assembled when asked
        # for by name or at L1, so nothing that depends on the section loses it.
        if "where_to_look" in wanted and (detail or sections is not None):
            result.where_to_look = discovery.where_to_look_section(self._ontology)
        if "stats" in wanted:
            result.stats = discovery.stats_section(self._graph)
        if "sync" in wanted:
            result.sync = discovery.sync_section(self._layout)
        if "constitution" in wanted:
            result.constitution = discovery.constitution_section(self._layout, detail=detail)
        if "inbox" in wanted:
            result.inbox = discovery.inbox_section(self._layout, self._graph, self._ontology.schemas, max_entities=cap)
        if "verification" in wanted:
            result.verification = discovery.verification_section(self._proposals, max_entities=cap, detail=detail)
        return result

    @verb.read(surfaces=_CLI)
    @audited("meta.suggest_profile")
    async def suggest_profile(self) -> ProfileSuggestResult:
        """Propose an update to your profile kernel from observed activity.

        Returns a NON-MUTATING proposal packet: your current full kernel, the
        entities projecting your identity (backlinks), recent activity, and a
        staleness read. Draft prose enriching the kernel from these signals, show
        it to the user, and apply the approved edit with
        ``entity.update(type="profile", id="me", body=...)``. This verb never
        mutates the kernel — the overlay (`me.distilled.md`) is auto-regenerated;
        the kernel stays human-gated (ADR 0016).
        """
        return discovery.profile_suggestion(self._layout, self._graph, self._ontology.schemas)

    @verb.write(surfaces=_SPOKE)
    @audited("meta.write_context_overlay")
    async def write_context_overlay(
        self,
        *,
        body: str,
        frontmatter: dict[str, object] | None = None,
    ) -> ContextOverlayResult:
        """Write the discovery memory overlay at `.a2kay/context.distilled.md`.

        The context overlay (distilled-overlay) is a regen target, not an entity:
        it is anchored on NO entity, so — unlike ``entity.write_distilled`` — it
        needs no type/id and writes a fixed path. Like every overlay it is
        indexer-skipped (``*.distilled.md``), so this does NOT re-index, does NOT
        touch search, and does NOT publish a ``ChangeEvent`` (an overlay write must
        never reach the trigger bus, or the regen job could self-fire). Still
        ``@audited`` (accountability) and inside the write scope (single-writer).
        """
        overlay = self._layout.context_distilled_path
        async with self._write_scope():
            written = write_document(overlay, Document(frontmatter=frontmatter or {}, body=body))
            WriteScope.touched(str(overlay.relative_to(self._layout.vault_root)))
        # `.a2kay/` lives under the vault root, so the overlay path is vault-relative.
        return ContextOverlayResult(path=str(overlay.relative_to(self._layout.vault_root)), version=written)

    @verb.write()
    @audited("meta.feedback", redact=("situation", "friction", "suggestion"))
    async def feedback(
        self,
        *,
        situation: str,
        friction: str,
        suggestion: str | None = None,
        kind: str = "ux",
    ) -> FeedbackResult:
        """Report friction: call this when a verb or response was unhandy, confusing, or missing.

        `situation` = what you were doing; `friction` = what got in the way; optional
        `suggestion` = how it should behave; `kind` ∈ `ux`|`bug`|`gap`|`confusion`
        (default `ux`). The report is saved as a diffable markdown note in the vault
        (`.a2kay/feedback/`) with an auto-attached trail of your recent calls — it is
        NOT a knowledge entity: it never enters the graph, search, or `intro`, and this
        write does not re-index or publish a change event.
        """
        if self._feedback is None:  # unwired unit context — nothing to persist
            msg = "feedback store is not wired on this MetaRouter"
            raise RuntimeError(msg)
        async with self._write_scope():
            record = self._feedback.write(
                situation=situation,
                friction=friction,
                suggestion=suggestion,
                kind=kind,
                instance=self._layout.instance,
                a2kay_version=a2kay.__version__,
            )
            WriteScope.touched(record.path)
        return FeedbackResult(path=record.path, kind=record.kind, ts=record.ts, source_tool=record.source_tool)

    tools = (intro, suggest_profile, write_context_overlay, feedback)


__all__ = ["MetaRouter"]
