from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from lean_wire import is_empty

from a2kay.core.schema.lists import ITEM_KIND
from a2kay.core.sensitivity import parse_level, rank
from a2kay.core.typed_errors import (
    InvalidArgumentError,
    LinkTargetKindError,
    TrustRaiseError,
    ValidationFailedError,
)
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import ref as entity_ref
from a2kay.core.uri import resolution_key
from a2kay.core.vault.vault_config import ROOT_KIND, read_vault_config
from a2kay.core.writes.write_plan import own_keys
from a2kay.routers import _base as verb
from a2kay.routers._entity_helpers import EntityHelpers
from a2kay.routers.entity_support import (
    alias_list,
    lowering,
)
from a2kay.services import addressing
from a2kay.services.content_checks import (
    alias_clashes,
    intended_shadows,
    names_of,
    normalized_title,
    shadow_clashes,
    stranded_labels,
    twin_findings,
)
from a2kay.services.discovery.sections import field_definition, required_when
from a2kay.services.entity.store import refuse_blocked
from a2kay.services.entity.view import entity_level
from a2kay.services.graph.store import CONTAINED_IN
from a2kay.services.validation import Finding, ValidationResult, ValidationService

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.events import ChangeEventBus
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.uri import EntityURI
    from a2kay.routers.entity_args import Patch
    from a2kay.services.entity.store import EntityStore
    from a2kay.services.links.resolution import LinkResolver, Resolution
    from a2kay.services.search.retrieval import Retrieval


class EntityPolicy(EntityHelpers, verb.Router):
    _store: EntityStore
    _events: ChangeEventBus | None
    _links: LinkResolver
    _validation: ValidationService
    _retrieval: Retrieval | None

    def _kinds(self) -> set[str]:
        schemas = self._ontology.schemas
        inline = {f.node_kind for s in schemas.values() for f in s.fields if f.node_kind is not None}
        return {*schemas, *inline}

    def _address(self, ref: str, visibility: Visibility) -> EntityURI:
        return addressing.resolve(self._graph, ref, kinds=self._kinds(), argument="ref", visibility=visibility)

    def _under_root(self, type_: str, supplied_id: str | None, parent: EntityURI | None) -> EntityURI | None:
        root_id = read_vault_config(self._vault).root_id
        if root_id is None:
            return parent
        root = f"{ROOT_KIND}/{root_id}"
        root_uri = entity_ref(ROOT_KIND, root_id)
        exists = self._graph.get_node(str(root_uri)) is not None
        if type_ == ROOT_KIND:
            if supplied_id == root_id:
                return parent
            msg = f"this vault has one {ROOT_KIND}, its root {root}; another cannot be created"
            hint = (
                f"put what you meant to make under {root}, as a kind that lives under a {ROOT_KIND}"
                if exists
                else f'create the root first: {{"type": "{ROOT_KIND}", "id": "{root_id}"}}'
            )
            raise InvalidArgumentError(msg, hint=hint, details={"argument": "type", "value": type_, "root": root})
        schema = self._ontology.schemas.get(type_)
        if parent is None and exists and schema is not None and ROOT_KIND in schema.parents and schema.root_pattern is None:
            return root_uri
        return parent

    def _parent(self, parent: str | None, visibility: Visibility) -> EntityURI | None:
        if is_empty(parent) or parent is None:
            return None
        return addressing.resolve_existing(self._graph, parent, kinds=self._kinds(), argument="parent", visibility=visibility)

    def _writing_scope(self, parent: EntityURI | None) -> str | None:
        return parent.anchor if parent is not None else None

    def _list_above(self, kind: str, parent: EntityURI | None) -> Entity | None:
        if kind != ITEM_KIND or parent is None or not self._store.exists(parent):
            return None
        return self._store.get(parent)

    def _refuse_lowering(self, current: Entity, sent: Mapping[str, object], new_parent: EntityURI | None) -> None:
        ref = current.ref.anchor
        if current.fields.get("trust") == "low" and "trust" in sent and sent["trust"] != "low":
            msg = f"trust_raise: {ref} is low-trust; an agent cannot take the mark off"
            raise TrustRaiseError(msg, details={"ref": ref})
        own = rank(parse_level(current.fields.get("sensitivity")))
        if "sensitivity" in sent:
            new_own = 0 if sent["sensitivity"] is None else rank(parse_level(sent["sensitivity"]) or "restricted")
            if new_own < own:
                raise lowering(ref, own, new_own)
        if new_parent is not None and new_parent != current.parent:
            level = entity_level(current, self._ontology.schemas.get(current.type), self._graph)
            parent_node = self._graph.get_node(str(new_parent))
            kind = self._ontology.schemas.get(current.type)
            kept = max(
                own, rank(kind.sensitivity) if kind is not None else 0, parent_node.sensitivity_eff if parent_node is not None else 0
            )
            if kept < level:
                raise lowering(ref, level, kept)

    def _admit(
        self,
        kind: str,
        sent: Mapping[str, object],
        *,
        visibility: Visibility,
        held: Mapping[str, object] | None = None,
        checked: Mapping[str, object] | None = None,
        mentions: Sequence[Finding] = (),
        under: Entity | None = None,
        scope: str | None = None,
    ) -> Resolution:
        resolution = self._links.resolve_input(kind, sent, visibility=visibility, held=held, scope=scope)
        findings = [
            *self._validation.removed_plugin_fields(kind, sent),
            *self._validation.validate_input(kind, sent if checked is None else checked, parent=under),
            *resolution.findings,
            *mentions,
        ]
        if findings:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(findings)))
        return resolution

    @contextlib.asynccontextmanager
    async def _refusal_carries_kind(self, kind: str) -> AsyncGenerator[None]:
        try:
            yield
        except (ValidationFailedError, LinkTargetKindError) as exc:
            schema = self._ontology.schemas.get(kind)
            if schema is None:
                raise
            declared = {f.name: f for f in schema.fields}
            findings = exc.details.get("findings")
            listed: list[object] = findings if isinstance(findings, list) else [exc.details]
            for finding in listed:
                if not isinstance(finding, dict):
                    continue
                name = str(finding.get("field") or "").split(".")[0]
                if name in declared:
                    spec = field_definition(declared[name], required_when=required_when(schema, name))
                    finding["spec"] = spec.model_dump(mode="json")
            exc.details["kind"] = kind
            exc.details["contract"] = f'intro(kinds=["{kind}"], purpose="write")'
            raise

    def _refuse_name_clashes(
        self,
        kind: str,
        current: Entity | None,
        *,
        title: str | None,
        fields: Mapping[str, object],
        parent: EntityURI | None,
        visibility: Visibility,
    ) -> None:
        scope = parent.anchor if parent is not None else ""
        mine = current.ref.anchor if current is not None else None
        moved = current is not None and current.parent != parent
        findings: list[Finding] = []
        if current is None and title:
            twins = [
                n.anchor
                for n in self._graph.nodes_named(title, visibility=visibility)
                if n.type == kind and normalized_title(n.title) == normalized_title(title) and self._scope_of(n.uri) == scope
            ]
            findings += twin_findings(kind, title, twins)
        held = set() if current is None or moved else {a.casefold() for a in alias_list(current.fields.get("aliases"))}
        names = [a for a in alias_list(fields.get("aliases")) if a.casefold() not in held]
        schema = self._ontology.schemas.get(kind)
        if schema is not None and schema.handle is not None and parent is not None and (current is None or moved):
            names += [label] if (label := schema.handle_label(self._graph.max_handle(str(parent)) + 1)) else []
        clashes = {name: self._answering(name, scope, mine, visibility) for name in dict.fromkeys(names)}
        findings += alias_clashes(clashes, scope)
        outer = self._outer_scopes(parent, visibility)
        hiding = {name: self._answering_around(name, outer, mine, visibility) for name in clashes}
        findings += shadow_clashes(hiding, scope, intended_shadows(fields.get("shadows")))
        if findings:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(findings)))

    def _answering(self, name: str, scope: str, mine: str | None, visibility: Visibility) -> set[str]:
        found = self._graph.nodes_named(name, visibility=visibility)
        return {n.anchor for n in found if n.anchor != mine and self._scope_of(n.uri) == scope}

    def _outer_scopes(self, parent: EntityURI | None, visibility: Visibility) -> set[str]:
        if parent is None:
            return set()
        return {"", *(n.anchor for n in self._graph.ancestors(str(parent), visibility=visibility) if n.anchor != parent.anchor)}

    def _answering_around(self, name: str, outer: set[str], mine: str | None, visibility: Visibility) -> set[str]:
        if not outer:
            return set()
        key = resolution_key(name).casefold()
        found = [n for n in self._graph.nodes_named(name, visibility=visibility) if n.anchor != mine and self._scope_of(n.uri) in outer]
        return {
            n.anchor
            for n in found
            if key
            in {resolution_key(w).casefold() for w in names_of(self._store.get(parse_uri(n.uri)), self._ontology.schemas.get(n.type))}
        }

    def _scope_of(self, uri: str) -> str:
        parents = [e.target_uri for e in self._graph.outgoing(uri) if e.edge_type == CONTAINED_IN and e.target_uri is not None]
        return addressing.ref_of(parents[0]) if parents else ""

    def _refuse_alias_changes(
        self,
        address: EntityURI,
        current: Entity,
        *,
        sent: Mapping[str, object],
        patch: Patch,
        new_parent: EntityURI | None,
        visibility: Visibility,
    ) -> None:
        if "aliases" in sent or "aliases" in patch.adding or new_parent is not None:
            held = sent.get("aliases", current.fields.get("aliases"))
            aliases = [*alias_list(held), *alias_list(patch.adding.get("aliases"))]
            shadows = [*alias_list(sent.get("shadows", current.fields.get("shadows"))), *alias_list(patch.adding.get("shadows"))]
            where = new_parent if new_parent is not None else current.parent
            self._refuse_name_clashes(
                address.type, current, title=None, fields={"aliases": aliases, "shadows": shadows}, parent=where, visibility=visibility
            )
        self._refuse_stranded_labels(address, current, sent, patch)

    def _refuse_stranded_labels(self, address: EntityURI, current: Entity, sent: Mapping[str, object], patch: Patch) -> None:
        if not ({"aliases"} & {*sent, *patch.adding, *patch.removing}):
            return
        held = alias_list(current.fields.get("aliases"))
        kept = alias_list(sent["aliases"]) if "aliases" in sent else held
        gone = {resolution_key(a) for a in alias_list(patch.removing.get("aliases"))}
        kept = [a for a in [*kept, *alias_list(patch.adding.get("aliases"))] if resolution_key(a) not in gone]
        kept_keys = {resolution_key(a) for a in kept}
        dropped = [a for a in held if resolution_key(a) not in kept_keys]
        if not dropped:
            return
        after = current.model_copy(update={"fields": {**current.fields, "aliases": kept}})
        holders = dict.fromkeys(self._holder_of(e.source_uri) for e in self._graph.backlinks(str(address)) if e.origin == "wikilink")
        sources = [self._store.get(parse_uri(uri)) for uri in holders]
        found = stranded_labels(after, dropped, sources, self._ontology.schemas)
        if found:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(found)))

    def _holder_of(self, uri: str) -> str:
        node = self._graph.get_node(uri)
        return node.derived_from if node is not None and node.derived_from is not None and not node.path else uri

    def _linked_names(self, address: EntityURI, fields: Mapping[str, object]) -> frozenset[str]:
        if "title" not in fields:
            return frozenset()
        return frozenset(resolution_key(e.text) for e in self._graph.backlinks(str(address)) if e.origin == "wikilink")

    def _refuse_new_broken_links(
        self, address: EntityURI, current: Entity, sent: Mapping[str, object], body: str, visibility: Visibility
    ) -> None:
        own = own_keys(address.type, address.id, {**current.fields, **sent})
        found = self._links.mention_findings(body, held=current.body, own=own, visibility=visibility, scope=address.anchor)
        if found:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(found)))
