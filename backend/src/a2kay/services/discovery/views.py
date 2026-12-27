"""Explicit discovery views, with bounded complete asks/skills pages (ADR 0068)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core import cursor as cursors
from a2kay.core.typed_errors import CursorMismatchError, InvalidArgumentError
from a2kay.services.discovery import sections as discovery
from a2kay.wire.models import AsksSection, DiscoveryCall, IntroResult

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.sensitivity import Visibility
    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.wire.models import ModelBudgetSummary


class DiscoveryViews:
    """Owner-requested operational views; no view expands the overview implicitly."""

    def __init__(
        self,
        layout: VaultLayout,
        ontology: OntologyStore,
        graph: GraphReads,
        model_budget: Callable[[], ModelBudgetSummary | None] = lambda: None,
    ) -> None:
        self.layout, self.ontology, self.graph = layout, ontology, graph
        self.model_budget = model_budget

    def page(self, view: str, *, cursor: str | None, visibility: Visibility, revision: str) -> IntroResult:
        result = self._content(view, visibility)
        scope = cursors.fingerprint([revision, view, visibility.ceiling, result.model_dump(mode="json")])
        result.revision = scope
        if view not in ("asks", "skills"):
            if cursor is not None:
                msg = "this focused view has no continuation"
                raise InvalidArgumentError(msg, hint=f"repeat intro(view={view!r}) without cursor")
            return result
        try:
            after = cursors.decode_bound(cursor, scope)
        except (CursorMismatchError, InvalidArgumentError) as exc:
            msg = "intro view changed or cursor scope differs" if isinstance(exc, CursorMismatchError) else "malformed intro view cursor"
            restart = DiscoveryCall(args={"view": view})
            raise type(exc)(
                msg, hint=f"restart with intro(view={view!r}) without cursor", details={"restart": restart.model_dump()}
            ) from exc
        key = after[1] if after is not None else "0"
        if not key.isdecimal():
            msg = "invalid focused-view cursor position"
            raise InvalidArgumentError(msg, hint=f"restart with intro(view={view!r}) without cursor")
        start = int(key)
        section = result.asks if view == "asks" else result.skills
        if section is None:
            msg = "focused view did not produce its section"
            raise RuntimeError(msg)
        rows = section.asks if isinstance(section, AsksSection) else section.skills
        if start > len(rows):
            msg = "focused-view cursor is beyond its contents"
            raise InvalidArgumentError(msg, hint=f"restart with intro(view={view!r}) without cursor")
        total = len(rows)
        if isinstance(section, AsksSection):
            section.asks = section.asks[start : start + 8]
            section.shown = len(section.asks)
        else:
            section.skills = section.skills[start : start + 8]
            section.total = total
        if start + 8 < total:
            result.next_call = DiscoveryCall(args={"view": view, "cursor": cursors.encode_bound(None, str(start + 8), scope)})
        return result

    def _content(self, view: str, visibility: Visibility) -> IntroResult:
        match view:
            case "asks":
                return IntroResult(
                    asks=discovery.asks_section(self.graph, max_entities=None, detail=True, visibility=visibility) or AsksSection(),
                    next=(
                        'Answer with update(ref="ask/<id>", version=<read version>, fields={"answer": ...}); '
                        "the asker applies it and deletes the ask."
                    ),
                )
            case "skills":
                return IntroResult(
                    skills=discovery.skills_section(self.graph, visibility=visibility),
                    next=(
                        'Load one with read(ref="skill/<name>"), not the client\'s own Skill tool; '
                        'find(type="skill", text=<the task>) ranks them.'
                    ),
                )
            case "stats":
                return IntroResult(
                    stats=discovery.stats_section(self.layout, self.graph, visibility=visibility, model_budget=self.model_budget)
                )
            case "user":
                return IntroResult(
                    user=discovery.user_section(self.layout, self.ontology.schemas, self.graph, detail=True, visibility=visibility)
                )
            case "constitution":
                return IntroResult(constitution=discovery.constitution_section(self.layout, self.ontology.installed_plugins(), detail=True))
            case "copilot":
                section = discovery.copilot_section(self.layout, detail=True)
                return IntroResult(copilot=section if section.text is not None else None)
            case _:
                msg = f"unknown intro view: {view[:80]}"
                raise InvalidArgumentError(msg, hint='intro(view="overview")', details={"argument": "view"})
