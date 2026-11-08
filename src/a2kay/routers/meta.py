"""Deterministic discovery, focused owner-requested views, and friction reports (ADR 0068)."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Literal

import a2kay
from a2kay.core.call_context import CLI_PRINCIPAL, base_visibility, current_call
from a2kay.core.typed_errors import InvalidArgumentError, UnknownTypeError
from a2kay.core.write_scope import WriteScope
from a2kay.routers import _base as verb
from a2kay.services import discovery
from a2kay.services.audit_middleware import audited
from a2kay.services.discovery_catalog import DiscoveryCatalog
from a2kay.services.discovery_views import DiscoveryViews
from a2kay.transport.version import build_identity
from a2kay.wire.models import DiscoveryCall, FeedbackResult, IntroResult, ProfileSuggestResult

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.services.feedback_store import FeedbackStore
    from a2kay.services.graph_store import GraphReads, GraphStore
    from a2kay.services.ontology_store import OntologyStore

# CLI-only operator surface (lean-mcp-surface): specialized profile tooling stays
# off the agent MCP surface.
_CLI: tuple[verb.Surface, ...] = ("cli",)


class MetaRouter(verb.Router):
    """`intro` discovers capabilities and explicit views; `feedback` reports friction."""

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
        view: Literal["overview", "asks", "stats", "user", "skills", "constitution", "copilot"] | None = None,
        plugin: str | None = None,
        group: str | None = None,
        kind: str | list[str] | None = None,
        purpose: Literal["read", "write"] | None = None,
        cursor: str | None = None,
    ) -> IntroResult:
        """Discover plugins/groups/kinds, or request a focused view: asks, stats, user, skills, constitution, copilot.
        Choose one of view/plugin/kind; group requires plugin. Purpose defaults to read; write gives rules.
        complete=false requires next_call before writing. Pass cursors unchanged. Find/read work directly; owner context is explicit.
        """
        if sum(value is not None for value in (view, plugin, kind)) > 1:
            msg = "view, plugin and kind are mutually exclusive"
            raise InvalidArgumentError(msg, hint='choose one selector, e.g. intro(view="overview")')
        if group is not None and plugin is None:
            msg = "group requires plugin"
            raise InvalidArgumentError(msg, hint='intro(plugin="kernel") lists its groups')
        if purpose is not None and plugin is None and kind is None:
            msg = "purpose requires plugin or kind"
            raise InvalidArgumentError(msg, hint='intro(plugin="kernel", purpose="write")')
        if kind is not None:
            if cursor is not None:
                msg = "kind contracts do not accept a directory cursor"
                raise InvalidArgumentError(msg, hint="repeat intro(kind=...) without cursor")
            return self._kinds(kind, purpose=purpose or "read")
        visibility = base_visibility(current_call())
        catalog = DiscoveryCatalog(self._ontology, self._layout)
        if plugin is not None or view in (None, "overview"):
            page = catalog.page(plugin=plugin, group=group, purpose=purpose or "read", cursor=cursor, visibility=visibility)
            result = IntroResult(catalog=page)
            if plugin is None:
                result.asks = discovery.asks_section(self._graph, visibility=visibility)
                result.next = (
                    'Find/read directly. intro(view="asks") lists questions; other views: stats, user, skills, constitution, copilot.'
                )
                result.build = build_identity()
            return result
        return DiscoveryViews(self._layout, self._ontology, self._graph).page(
            view, cursor=cursor, visibility=visibility, revision=catalog.revision
        )

    def _kinds(self, kind: str | list[str], *, purpose: Literal["read", "write"]) -> IntroResult:
        named = [k.strip() for k in ([kind] if isinstance(kind, str) else kind) if k.strip()]
        if not named:
            msg = "kind must name at least one registered kind"
            raise InvalidArgumentError(msg, hint='intro(view="overview") discovers installed plugins')
        call = current_call()
        cli = call is None or call.principal == CLI_PRINCIPAL
        try:
            if purpose == "read":
                found = [discovery.read_structure(self._ontology, name, cli=cli) for name in named]
                return IntroResult(kinds=found, purpose=purpose) if isinstance(kind, list) else IntroResult(kind=found[0], purpose=purpose)
            return discovery.write_contract(self._ontology, self._layout, named, single=not isinstance(kind, list), cli=cli)
        except UnknownTypeError as exc:
            registered = sorted({*self._ontology.schemas, *self._ontology.inline_kinds})
            unknown = str(exc.details.get("type", ""))[:80]
            candidates = exc.details.get("candidates", [])
            msg = f"ambiguous kind: {unknown}" if candidates else f"unknown kind: {unknown}"
            raise UnknownTypeError(
                msg,
                hint='intro(view="overview") discovers installed plugins',
                details={
                    "type": unknown,
                    "registered": registered[:8],
                    "registered_total": len(registered),
                    "candidates": candidates[:8],
                    "restart": DiscoveryCall(args={"view": "overview"}).model_dump(),
                },
            ) from exc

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


__all__ = ["MetaRouter"]
