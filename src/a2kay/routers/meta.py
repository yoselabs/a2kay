"""MetaRouter — the discovery handshake (ADR 0015) and the friction report.

A cold agent calls ``intro`` first to learn the knowledge base's shape: who the owner
is, the kinds of entity by group (names only), and how to find the parent a write files
under. ``intro`` assembles its manifest from existing sources only (no mutation) under
progressive-disclosure tiers — L0 by default, L1 with ``detail=True``; what is empty or
stock is left out, and nothing in it grows with the vault (ADR 0068). ``intro(kind=…)``
returns one kind's structure and routes instead.

This is the 5th top-level router (≤6 cap from spike S5).
"""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Literal

import a2kay
from a2kay.core import constitution
from a2kay.core.call_context import CLI_PRINCIPAL, base_visibility, current_call
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.write_scope import WriteScope
from a2kay.routers import _base as verb
from a2kay.services import discovery
from a2kay.services.audit_middleware import audited
from a2kay.services.discovery_catalog import DiscoveryCatalog
from a2kay.transport.version import build_identity
from a2kay.wire.models import FeedbackResult, IntroResult, ProfileSuggestResult

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.services.feedback_store import FeedbackStore
    from a2kay.services.graph_store import GraphReads, GraphStore
    from a2kay.services.ontology_store import OntologyStore

#: Every section ``intro`` assembles, in the order the manifest carries them. ``guide`` is the two pointers
#: (``find_first`` and ``next``); ``ontology`` (the kinds with their triggers and counts) and ``stats`` are asked for.
SECTIONS = ("copilot", "user", "groups", "guide", "constitution", "skills", "ontology", "stats", "asks")

#: What the first screen holds (ADR 0068). ``copilot``, ``skills`` and ``asks`` are in it only when the vault has some.
FIRST_SCREEN = ("copilot", "user", "groups", "guide", "constitution", "skills", "asks")

# CLI-only operator surface (lean-mcp-surface): specialized profile tooling stays
# off the agent MCP surface.
_CLI: tuple[verb.Surface, ...] = ("cli",)


#: The most entities a skills or asks section lists. Was the caller's ``max_entities_per_section``,
#: which most sections ignored (mcp-feedback r3 §3); one fixed number promises nothing it breaks.
_SECTION_ROWS = 5


class MetaRouter(verb.Router):
    """Start here: `intro` explains the vault and its kinds; `feedback` reports what did not work."""

    slug = "meta"

    def __init__(
        self,
        *,
        layout: VaultLayout,
        ontology: OntologyStore,
        graph: GraphStore,
        write_scope: WriteScope | None = None,
        feedback: FeedbackStore | None = None,
    ) -> None:
        super().__init__()
        self._layout = layout
        self._ontology = ontology
        self._graph: GraphReads = graph  # reads only (architecture review 4)
        # The shared write scope (one per serve process, also held by the entity store) so
        # the feedback write serializes with entity writes and is committed.
        self._write_scope = write_scope or WriteScope()
        # The friction sink (feedback-loop). Optional so unit tests that don't
        # exercise feedback can omit it; app wiring always injects it.
        self._feedback = feedback

    @verb.read()
    @audited("meta.intro")
    async def intro(
        self,
        *,
        kind: str | list[str] | None = None,
        omit_base: bool = False,
        sections: list[str] | None = None,
        detail: bool = False,
        brief: bool = False,
        view: Literal["overview"] | None = None,
        plugin: str | None = None,
        group: str | None = None,
        purpose: Literal["read", "write"] | None = None,
        cursor: str | None = None,
    ) -> IntroResult:
        """Discover installed plugins, groups and kinds. Plugin navigation is paginated.
        `intro(kind=…)` gives rules and find routes before a kind's first write. With no selectors,
        the owner and existing sections remain available during the redesign.
        """
        if any(value is not None for value in (view, plugin, group, cursor)):
            if any((kind is not None, sections is not None, detail, brief, omit_base)):
                msg = "catalog selectors cannot be combined with kind or legacy options"
                raise InvalidArgumentError(msg)
            if (view is not None and plugin is not None) or (group is not None and plugin is None):
                msg = "view/plugin are exclusive; group requires plugin"
                raise InvalidArgumentError(msg)
            if view is not None and purpose is not None:
                msg = "purpose requires plugin or kind"
                raise InvalidArgumentError(msg)
            page = DiscoveryCatalog(self._ontology, self._layout).page(
                plugin=plugin, group=group, purpose=purpose or "read", cursor=cursor, visibility=base_visibility(current_call())
            )
            return IntroResult(catalog=page)
        if purpose is not None and kind is None:
            msg = "purpose requires plugin or kind"
            raise InvalidArgumentError(msg)
        return self._legacy_intro(kind=kind, omit_base=omit_base, sections=sections, detail=detail, brief=brief)

    def _legacy_intro(
        self, *, kind: str | list[str] | None, omit_base: bool, sections: list[str] | None, detail: bool, brief: bool
    ) -> IntroResult:
        named = [k.strip() for k in ([kind] if isinstance(kind, str) else kind or []) if k.strip()]
        if named:
            rules = constitution.plugin_rules(self._ontology.installed_plugins()).then(constitution.read(self._layout.constitution_path))
            sent: set[str] = set()  # a rule shared by several kinds rides with the first of them only
            call = current_call()
            cli = call is None or call.principal == CLI_PRINCIPAL  # a terminal reads a route as a command, an agent as a call
            found = [
                discovery.kind_structure(self._ontology, k, constitution=rules, omit_base=omit_base, sent=sent, cli=cli, brief=brief)
                for k in named
            ]
            # One kind named as a string is `kind`; a list, even of one, is `kinds` in its order.
            return IntroResult(kinds=found) if isinstance(kind, list) else IntroResult(kind=found[0])
        unknown = sorted(set(sections or ()) - set(SECTIONS))
        if unknown:
            msg = f"invalid_argument: no intro section {unknown[0]!r}"
            raise InvalidArgumentError(msg, details={"argument": "sections", "value": unknown, "allowed": list(SECTIONS)})
        wanted = set(sections) if sections is not None else set(SECTIONS if detail else FIRST_SCREEN)
        return self._manifest(wanted, detail=detail, cap=_SECTION_ROWS)

    def _manifest(self, wanted: set[str], *, detail: bool, cap: int) -> IntroResult:
        """The sections in ``wanted``, assembled from existing sources only. Intro takes no
        opt-in: an agent sees normal content here, whatever it may ask for elsewhere."""
        visibility = base_visibility(current_call())
        result = IntroResult()
        if "copilot" in wanted:
            copilot = discovery.copilot_section(self._layout, detail=detail)
            result.copilot = copilot if copilot.text is not None else None
        if "user" in wanted:
            result.user = discovery.user_section(self._layout, self._ontology.schemas, self._graph, detail=detail, visibility=visibility)
        if "groups" in wanted:
            result.groups = discovery.groups_section(self._ontology)
        if "guide" in wanted:
            result.find_first, result.next = discovery.FIND_FIRST, discovery.NEXT
            result.build = build_identity()
        if "constitution" in wanted:
            result.constitution = discovery.constitution_section(self._layout, self._ontology.installed_plugins(), detail=detail)
        if "skills" in wanted:
            skills = discovery.skills_section(self._layout, max_entities=cap)
            result.skills = skills if skills.skills else None
        if "ontology" in wanted:
            result.ontology = discovery.catalogue_section(self._ontology, self._graph, detail=detail, visibility=visibility)
        if "stats" in wanted:
            result.stats = discovery.stats_section(self._layout, self._graph, visibility=visibility)
        if "asks" in wanted:
            result.asks = discovery.asks_section(self._graph, max_entities=cap, detail=detail)
        return result

    @verb.read(surfaces=_CLI)
    @audited("meta.suggest_profile")
    async def suggest_profile(self) -> ProfileSuggestResult:
        """Propose an update to your profile kernel from observed activity.

        Returns a NON-MUTATING proposal packet: your current full kernel, the
        entities projecting your identity (backlinks), recent activity, and a
        staleness read. Draft prose enriching the kernel from these signals, show
        it to the user, and apply the approved edit with an ``update`` of
        ``profile/me``. This verb never mutates the kernel — the overlay
        (`me.distilled.md`) is auto-regenerated; the kernel stays human-gated (ADR 0037).
        """
        return discovery.profile_suggestion(self._layout, self._graph, self._ontology.schemas, visibility=base_visibility(current_call()))

    @verb.write(hints=verb.ADDS)
    @audited("meta.feedback", redact=("situation", "friction", "suggestion"))
    async def feedback(
        self,
        *,
        situation: str,
        friction: str,
        suggestion: str | None = None,
        kind: str = "ux",
    ) -> FeedbackResult:
        """Report friction: a tool or reply that was unhandy, confusing or missing. `situation`: what you were doing;
        `friction`: what got in the way; `suggestion`: how it should behave; `kind`: ux, bug, gap, confusion.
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
        return FeedbackResult(id=PurePosixPath(record.path).stem, kind=record.kind, ts=record.ts, source_tool=record.source_tool)

    tools = (intro, suggest_profile, feedback)


__all__ = ["SECTIONS", "MetaRouter"]
