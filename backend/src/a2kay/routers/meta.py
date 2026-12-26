"""Deterministic discovery, focused owner-requested views, and friction reports (ADR 0068)."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Literal

import a2kay
from a2kay.core.call_context import CLI_PRINCIPAL, base_visibility, current_call
from a2kay.core.typed_errors import InvalidArgumentError, UnknownTypeError
from a2kay.core.write_scope import WriteScope
from a2kay.routers import _base as verb
from a2kay.services.audit.middleware import audited
from a2kay.services.discovery import sections as discovery
from a2kay.services.discovery.catalog import DiscoveryCatalog
from a2kay.services.discovery.views import DiscoveryViews
from a2kay.services.history.sync import MergeLock
from a2kay.services.jobs.budgets import budget_summary
from a2kay.transport.version import build_identity
from a2kay.wire.models import DiscoveryCall, FeedbackResult, IntroResult, ProfileSuggestResult

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.services.audit.feedback_store import FeedbackStore
    from a2kay.services.graph.store import GraphReads, GraphStore
    from a2kay.services.ontology_store import OntologyStore

# CLI-only operator surface (lean-mcp-surface): specialized profile tooling stays
# off the agent MCP surface.
_CLI: tuple[verb.Surface, ...] = ("cli",)


class MetaRouter(verb.Router):
    """`intro` discovers capabilities and explicit views; `feedback` reports friction."""

    slug = "meta"
    group_description = "`intro` discovers capabilities and explicit views; `feedback` reports friction."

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
        self._lock = MergeLock(layout.vault_root, layout.history_status_path)
        self._ontology = ontology
        self._graph: GraphReads = graph  # reads only (architecture review 4)
        # The shared write scope (one per serve process, also held by the entity store) so
        # the feedback write serializes with entity writes and is committed.
        self._write_scope = write_scope or WriteScope()
        # The friction sink (feedback-loop). Optional so unit tests that don't
        # exercise feedback can omit it; app wiring always injects it.
        self._feedback = feedback

    @verb.read(name="meta_intro")
    @audited("meta.intro")
    async def intro(
        self,
        *,
        view: Literal["overview", "asks", "stats", "user", "skills", "constitution", "copilot"] | None = None,
        plugin: str | None = None,
        group: str | None = None,
        kinds: list[str] | None = None,
        purpose: Literal["read", "write", "both"] | None = None,
        cursor: str | None = None,
    ) -> IntroResult:
        """Discover plugins/groups/kinds, or a focused view: asks, stats, user, constitution, copilot,
        skills (a2kay's own). Choose view/plugin/kinds (nonempty canonical array); group requires plugin.
        Purpose: read (default), write rules, or both. complete=false requires next_call before writing. Pass cursors
        unchanged. Find/read work directly; owner context explicit.
        """
        if (locked := self._lock.message()) is not None:
            return IntroResult(health=locked, build=build_identity())
        if sum(value is not None for value in (view, plugin, kinds)) > 1:
            msg = "view, plugin and kinds are mutually exclusive"
            raise InvalidArgumentError(msg, hint='choose one selector, e.g. intro(view="overview")')
        if group is not None and plugin is None:
            msg = "group requires plugin"
            raise InvalidArgumentError(msg, hint='intro(plugin="kernel") lists its groups')
        if purpose is not None and plugin is None and kinds is None:
            msg = "purpose requires plugin or kinds"
            raise InvalidArgumentError(msg, hint='intro(plugin="kernel", purpose="write")')
        if kinds is not None:
            if cursor is not None:
                msg = "kind contracts do not accept a directory cursor"
                raise InvalidArgumentError(msg, hint="repeat intro(kinds=[...]) without cursor")
            return self._kinds(kinds, purpose=purpose or "read")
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
        return DiscoveryViews(self._layout, self._ontology, self._graph, model_budget=lambda: budget_summary(self._layout)).page(
            view, cursor=cursor, visibility=visibility, revision=catalog.revision
        )

    def _kinds(self, named: list[str], *, purpose: Literal["read", "write", "both"]) -> IntroResult:
        if not isinstance(named, list) or not named or any(not isinstance(k, str) or not k or k != k.strip() for k in named):
            msg = "kinds must be a nonempty array of canonical kind names"
            raise InvalidArgumentError(msg, hint='intro(view="overview") discovers installed plugins')
        call = current_call()
        cli = call is None or call.principal == CLI_PRINCIPAL
        try:
            return discovery.kind_contract(self._ontology, self._layout, named, purpose=purpose, cli=cli)
        except UnknownTypeError as exc:
            registered = sorted({*self._ontology.schemas, *self._ontology.inline_kinds})
            unknown = str(exc.details.get("type", ""))[:80]
            found = exc.details.get("candidates")
            candidates: list[object] = found if isinstance(found, list) else []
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

    @verb.read(name="meta_suggest_profile", surfaces=_CLI)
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

    @verb.write(name="meta_feedback", destructive=False, idempotent=False)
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


__all__ = ["MetaRouter"]
