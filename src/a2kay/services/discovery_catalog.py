"""Deterministic plugin/group navigation over registered definitions (ADR 0068).

Only authored ontology and installed metadata participate. The catalog never reads entity
bodies, calls a model, or treats a directory card as proof that personal data is present.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from a2kay.core import cursor as cursors
from a2kay.core.plugin_groups import PluginMetadata, plugin_manifests
from a2kay.core.routes import mcp_call
from a2kay.core.schema import EntityType, RouteSpec
from a2kay.core.typed_errors import CursorMismatchError, InvalidArgumentError
from a2kay.services.ontology_store import CORE_KINDS
from a2kay.wire.models import CatalogCard, CatalogPage, DiscoveryCall

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.ontology_store import OntologyStore

Purpose = Literal["read", "write"]
PAGE_ROWS = 8
PAGE_CHARS = 1400


class DiscoveryCatalog:
    """The installed ontology's navigation choices and deterministic revision."""

    def __init__(self, ontology: OntologyStore, layout: VaultLayout) -> None:
        self.kinds = {**ontology.inline_kinds, **ontology.schemas}
        self.aspects = ontology.aspects
        installed = ontology.installed_plugins()
        self.metadata = plugin_manifests(installed, layout.plugin_marker)
        self.owners = {name: plugin for plugin, meta in self.metadata.items() for name in meta.kinds if name in self.kinds}
        for name in self.kinds:
            self.owners.setdefault(name, name.partition(".")[0] if "." in name and name.partition(".")[0] in installed else "owner")
        self.owners.update({name: "core" for name in CORE_KINDS if name in self.kinds})
        self.plugins = sorted(set(installed) | set(self.owners.values()))
        self.metadata["core"] = PluginMetadata(description="Owner identity and questions requiring the owner's decision.")
        self.metadata.setdefault("owner", PluginMetadata(description="Additional registered kinds without owning plugin metadata."))
        self.revision = cursors.fingerprint(
            {
                "kinds": {name: kind.model_dump(mode="json") for name, kind in self.kinds.items()},
                "aspects": {name: aspect.model_dump(mode="json") for name, aspect in self.aspects.items()},
                "plugins": self.plugins,
                "metadata": {name: meta.model_dump(mode="json") for name, meta in self.metadata.items()},
            }
        )

    def page(self, *, plugin: str | None, group: str | None, purpose: Purpose, cursor: str | None, visibility: Visibility) -> CatalogPage:
        """One complete directory page; a cursor cannot cross branch, purpose, revision or visibility."""
        args = {"view": "overview"} if plugin is None else {"plugin": plugin, "purpose": purpose}
        if group is not None:
            args["group"] = group
        cards = sorted(self._cards(plugin, group, purpose), key=lambda card: card.key)
        scope = cursors.fingerprint([self.revision, args, visibility.ceiling])
        try:
            after = cursors.decode_bound(cursor, scope)
        except (CursorMismatchError, InvalidArgumentError) as exc:
            msg = (
                "intro catalog changed or cursor scope differs"
                if isinstance(exc, CursorMismatchError)
                else "malformed intro catalog cursor"
            )
            restart = DiscoveryCall(args=args)
            route = mcp_call(RouteSpec(ask="Restart discovery", verb="intro", args=args))
            raise type(exc)(msg, hint=f"restart with {route} without cursor", details={"restart": restart.model_dump()}) from exc
        remaining = [card for card in cards if after is None or card.key > after[1]]
        chosen = remaining[:PAGE_ROWS]
        metadata = self.metadata.get(plugin, PluginMetadata()) if plugin is not None else PluginMetadata()
        guidance = (metadata.write_guidance or metadata.guidance) if purpose == "write" else metadata.read_guidance
        guidance = guidance if plugin is not None else ""
        page = CatalogPage(revision=self.revision, plugin=plugin, group=group, guidance=guidance or None, items=chosen, total=len(cards))
        while chosen:
            page.items = list(chosen)
            more = len(remaining) > len(chosen)
            page.next_cursor = cursors.encode_bound(None, chosen[-1].key, scope) if more else None
            page.next = DiscoveryCall(args={**args, "cursor": page.next_cursor}) if page.next_cursor else None
            if len(page.model_dump_json()) <= PAGE_CHARS:
                return page
            chosen.pop()
        if remaining or len(page.model_dump_json()) > PAGE_CHARS:
            msg = "a catalog card or its guidance exceeds its response budget"
            raise InvalidArgumentError(msg, details={"argument": "catalog"})
        return page

    def _cards(self, plugin: str | None, group: str | None, purpose: Purpose) -> list[CatalogCard]:
        if plugin is None:
            return [self._plugin(name, purpose) for name in self.plugins]
        if plugin not in self.plugins:
            argument = "plugin"
            raise self._unknown(argument, plugin, self.plugins)
        kinds = [name for name in sorted(self.kinds) if self.owners[name] == plugin]
        aspects = [aspect for aspect in self.aspects.values() if aspect.plugin == plugin]
        groups = {self._group(name) for name in kinds} | ({"other"} if aspects else set())
        declared = self.metadata.get(plugin, PluginMetadata()).groups
        groups |= declared.keys()
        if group is None:
            return [
                CatalogCard(
                    name=name,
                    category="group",
                    about=declared.get(name, "Registered choices.")[:160],
                    next=DiscoveryCall(args={"plugin": plugin, "group": name, "purpose": purpose}),
                )
                for name in sorted(groups)
            ]
        if group not in groups:
            argument = "group"
            raise self._unknown(argument, group, sorted(groups))
        return self._entries(kinds, plugin, group, purpose)

    def _entries(self, kinds: list[str], plugin: str, group: str, purpose: Purpose) -> list[CatalogCard]:
        """The kinds and applicable aspects at one selected plugin/group leaf."""
        aspects = [aspect for aspect in self.aspects.values() if aspect.plugin == plugin]
        cards = [self._kind(name, purpose) for name in kinds if self._group(name) == group]
        if group == "other":
            cards.extend(
                CatalogCard(
                    name=a.name,
                    category="aspect",
                    about=a.guidance[:160],
                    applies_to=list(a.aspect_of),
                    next=DiscoveryCall(args={"kind": list(a.aspect_of), "purpose": purpose}),
                )
                for a in aspects
            )
        return sorted(cards, key=lambda card: card.key)

    def _plugin(self, name: str, purpose: Purpose) -> CatalogCard:
        metadata = self.metadata.get(name, PluginMetadata())
        about = metadata.description or next(
            (a.guidance for a in self.aspects.values() if a.plugin == name), "Registered ontology choices."
        )
        return CatalogCard(name=name, category="plugin", about=about[:160], next=DiscoveryCall(args={"plugin": name, "purpose": purpose}))

    def _kind(self, name: str, purpose: Purpose) -> CatalogCard:
        kind = self.kinds[name]
        return CatalogCard(
            name=name, category="kind", about=kind.when_to_use[:160], next=DiscoveryCall(args={"kind": name, "purpose": purpose})
        )

    def _group(self, name: str) -> str:
        kind = self.kinds[name]
        return (kind.group if isinstance(kind, EntityType) else "") or "other"

    @staticmethod
    def _unknown(argument: str, value: str, allowed: list[str]) -> InvalidArgumentError:
        return InvalidArgumentError(
            f"unknown intro {argument}: {value[:80]}",
            hint='restart with intro(view="overview")',
            details={"argument": argument, "allowed": allowed[:8], "total": len(allowed)},
        )
