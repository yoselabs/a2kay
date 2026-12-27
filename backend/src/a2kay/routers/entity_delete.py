"""The delete verb of :class:`~a2kay.routers.entity.EntityRouter`: what refers to an entity, and where its links go."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, overload

from any_markdown import Markdown, WikiLink, parse_one

from a2kay.core.calls.call_context import base_visibility, current_call
from a2kay.core.events import publish_change
from a2kay.core.link import Link
from a2kay.core.typed_errors import (
    InvalidArgumentError,
    ReferencedRequiredError,
)
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import resolution_key
from a2kay.core.version import unseal
from a2kay.routers import _base as verb
from a2kay.routers.entity_create import EntityCreates
from a2kay.routers.entity_support import (
    one_ref,
    version_of,
)
from a2kay.services import addressing
from a2kay.services.audit.middleware import audited
from a2kay.services.validation import basis_findings
from a2kay.wire.models import (
    ChangeBatchResult,
    DeleteResult,
)

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

    from a2kay.core.uri import EntityURI


def _via(edge_type: str) -> str:
    """Where a link to an entity sits: ``body`` for a ``[[mention]]``, ``field:<name>`` for a link field."""
    return "body" if edge_type == "mention" else f"field:{edge_type}"


def _links_to(value: object, keys: Collection[str]) -> bool:
    """Whether a field value is a link to one of ``keys``: a stored :class:`Link`, or text written as ``[[link]]``."""
    if isinstance(value, Link):
        return resolution_key(value.anchor) in keys
    return isinstance(value, str) and (link := parse_one(value)) is not None and resolution_key(link.anchor) in keys


def _without_links(fields: Mapping[str, object], keys: Collection[str]) -> dict[str, object]:
    """The fields that change when every ``[[link]]`` to one of ``keys`` is removed: a list
    that keeps other values, and ``None`` for a field left with nothing."""
    changed: dict[str, object] = {}
    for name, value in fields.items():
        if isinstance(value, list):
            kept = [v for v in cast("list[object]", value) if not _links_to(v, keys)]
            if len(kept) != len(value):
                changed[name] = kept or None
        elif _links_to(value, keys):
            changed[name] = None
    return changed


def _with_links_moved(fields: Mapping[str, object], keys: Collection[str], target: Link) -> dict[str, object]:
    """The fields that change when every link to one of ``keys`` names ``target`` instead: a list
    keeps its order and holds ``target`` once."""

    def moved(value: object) -> object:
        return target if isinstance(value, Link) else target.stored

    changed: dict[str, object] = {}
    for name, value in fields.items():
        if isinstance(value, list):
            items = [moved(v) if _links_to(v, keys) else v for v in cast("list[object]", value)]
            if any(_links_to(v, keys) for v in cast("list[object]", value)):
                seen: set[str] = set()
                changed[name] = [v for v in items if (k := _link_key(v)) is None or not (k in seen or seen.add(k))]
        elif _links_to(value, keys):
            changed[name] = moved(value)
    return changed


def _link_key(value: object) -> str | None:
    """What a link value names, in the form links are matched in; ``None`` for a value that is no link."""
    if isinstance(value, Link):
        return resolution_key(value.anchor)
    link = parse_one(value) if isinstance(value, str) else None
    return None if link is None else resolution_key(link.anchor)


class EntityDeletes(EntityCreates):
    """Delete entities, moving or dropping the links that name them."""

    @overload
    async def delete(
        self, *, ref: str, version: str | None = None, force: bool = False, replace_with: str | None = None
    ) -> DeleteResult: ...
    @overload
    async def delete(
        self, *, items: list[dict[str, object]], force: bool = False, replace_with: str | None = None
    ) -> ChangeBatchResult: ...
    @verb.write(name="entity_delete", destructive=True, idempotent=True)
    @audited("entity.delete")
    async def delete(
        self,
        *,
        ref: str | None = None,
        version: str | None = None,
        force: bool = False,
        replace_with: str | None = None,
        items: list[dict[str, object]] | None = None,
    ) -> DeleteResult | ChangeBatchResult:
        """Delete an entity. Refused while it holds children or a `[[link]]` names it (`details.links`),
        unless `force` (body link becomes text, field link goes) or `replace_with` (a same-kind survivor: links name it).
        `items` (up to 100 of `ref`, `version`, `replace_with`): one commit; `force`, `replace_with` beside it default.
        """
        if items is not None:
            return await self._change_each(
                self.delete, items, {"ref": ref, "version": version, "force": force or None, "replace_with": replace_with}, "delete"
            )
        ref = one_ref(ref, "delete")
        visibility = base_visibility(current_call())
        address = self._address(ref, visibility)
        uri = str(address)
        async with self._store.write():
            survivor = None if replace_with is None else self._survivor(address, self._address(replace_with, visibility))
            if version is not None:
                version = unseal(version, version_of(self._store.get(address)))
            # Children are never orphaned, not even by `force`: a forced delete of a parent left
            # them at the top level, where nobody looks (mcp-feedback r3 W3).
            children = [addressing.ref_of(n.uri) for n in self._graph.contains(uri, transitive=False) if n.derived_from is None]
            if children:
                msg = f"has_children: {address.anchor} holds {len(children)} children; move or delete them first"
                raise ReferencedRequiredError(
                    msg,
                    hint="move each child with update(parent=…) or delete it, then delete this",
                    details={"ref": address.anchor, "children": children[:50], "reason": "has_children"},
                )
            required: list[str] = []
            # A `[[…]]` naming it would be a broken ref once it is gone (zero broken refs).
            named = [e for e in self._graph.backlinks(uri) if e.origin in {"wikilink", "frontmatter_ref"}]
            # Where each link sits decides how to remove it: a body link by `edits`, a field by
            # `remove`, or `fields` with null (r9: both read as the same ref and text, and the hint named only edits).
            links = [{"ref": addressing.ref_of(e.source_uri), "text": e.text, "via": _via(e.edge_type)} for e in named]
            by_source: dict[str, set[str]] = {}
            for e in named:
                by_source.setdefault(e.source_uri, set()).add(e.key)
            if force and survivor is None:
                self._refuse_emptied_required(by_source)
            if links and not force and survivor is None:
                msg = f"referenced_required: {address.anchor}"
                raise ReferencedRequiredError(
                    msg,
                    hint=(
                        "remove each link in details.links: via body with update(edits=…), via field:<name> with "
                        "update(remove={<name>: [<ref>]}) for a set, update(fields={<name>: null}) otherwise; "
                        "or pass force=true, which does both"
                    ),
                    details={"ref": address.anchor, "links": links},
                )
            with self._conflict_carries_current():
                self._store.remove(address, if_version=version, force=force)
            # A delete leaves no broken ref: a link moves to the survivor; a forced one becomes its text, a field link goes.
            # The survivor's own link to what is deleted has nowhere to move to, so it is dropped like a forced one.
            unlinked = [
                source
                for source, keys in by_source.items()
                if (self._unlink(source, keys) if survivor is None or source == str(survivor) else self._relink(source, keys, survivor))
            ]
            required = list(dict.fromkeys([*required, *map(addressing.ref_of, unlinked)]))
        publish_change(self._events, address, "deleted", instance=self._instance)
        for source in unlinked:
            publish_change(self._events, parse_uri(source), "updated", instance=self._instance)
        return DeleteResult(ref=address.anchor, dangling_referrers=required)

    def _survivor(self, address: EntityURI, survivor: EntityURI) -> EntityURI:
        """The entity a deleted duplicate's links move to: another entity of the same kind that exists."""
        if survivor == address:
            msg = f"invalid_argument: replace_with names the entity being deleted: {address.anchor}"
            raise InvalidArgumentError(msg, details={"argument": "replace_with", "value": address.anchor})
        if survivor.type != address.type:
            msg = f"invalid_argument: replace_with {survivor.anchor} is a {survivor.type}, not a {address.type}"
            raise InvalidArgumentError(msg, details={"argument": "replace_with", "value": survivor.anchor, "kind": address.type})
        self._store.get(survivor)
        return survivor

    def _relink(self, source_uri: str, keys: Collection[str], survivor: EntityURI) -> bool:
        """Point each ``[[link]]`` in ``source_uri``'s body and each link field value naming one of ``keys`` at
        ``survivor``, keeping a label it had, now the survivor's title. Whether anything changed."""
        address = parse_uri(source_uri)
        current = self._store.get(address)
        anchor = survivor.anchor
        title = self._store.get(survivor).title or anchor

        def moved(link: WikiLink) -> str:
            base, hash_, section = link.anchor.partition("#")
            if resolution_key(base) not in keys:
                return link.text
            return f"[[{anchor}{hash_}{section}{'' if link.name is None else f'|{title}'}]]"

        body = Markdown(current.body).replace_wikilinks(moved).text
        fields = _with_links_moved(current.fields, keys, Link(ref=survivor, text=title))
        if not fields and body == current.body:
            return False
        self._store.save(address, fields=fields, body=body if body != current.body else None, force=True)
        return True

    def _unlink(self, source_uri: str, keys: Collection[str]) -> bool:
        """Turn each ``[[link]]`` in ``source_uri``'s body whose anchor is one of ``keys`` into its
        display text, and remove each such link from its fields. Whether anything changed.

        A field keeps no text in place of the link: text in a link field is a link by name,
        and it bound to the next entity created with that name (mcp-feedback r3 W1)."""
        address = parse_uri(source_uri)
        current = self._store.get(address)

        def plain(link: WikiLink) -> str:
            return link.display if resolution_key(link.anchor) in keys else link.text

        body = Markdown(current.body).replace_wikilinks(plain).text
        fields = _without_links(current.fields, keys)
        if not fields and body == current.body:
            return False
        self._store.save(address, fields=fields, body=body if body != current.body else None, force=True)
        return True

    def _refuse_emptied_required(self, by_source: Mapping[str, Collection[str]]) -> None:
        """Refuse a forced delete that would leave a required field of a referrer empty, before
        anything is written."""
        emptied: list[dict[str, str]] = []
        for source, keys in by_source.items():
            address = parse_uri(source)
            current = self._store.get(address)
            schema = self._schema(address.type)
            changed = _without_links(current.fields, keys)
            gone = {name for name, value in changed.items() if value is None}
            emptied += [{"ref": address.anchor, "field": f.name} for f in schema.fields if f.required and f.name in gone]
            # A rule over several fields (a record or evidence or a stated loss) is broken by the same cascade.
            after = {k: v for k, v in {**current.fields, **changed}.items() if v is not None}
            before = {f.reason for f in basis_findings(schema, current.fields)}
            emptied += [
                {"ref": address.anchor, "field": f.field or "", "rule": f.reason}
                for f in basis_findings(schema, after)
                if f.reason not in before
            ]
        if emptied:
            names = ", ".join(dict.fromkeys(item["ref"] for item in emptied))
            msg = f"required_link: deleting it would leave {names} without what its rules require"
            raise ReferencedRequiredError(
                msg,
                hint=(
                    f"for each of {names}: delete or retire it too; or give it another basis first (add the new evidence "
                    "or derived_from, then remove the old); or edit the evidence in place (update the observation or "
                    "record rather than delete it); or say why none exists in source_lost on it"
                ),
                details={"emptied": emptied, "reason": "required_link"},
            )
