"""What is left of :class:`a2kay.routers.entity.EntityRouter` once storage moved out.

``EntityHelpers`` was the router's path-resolution, composition, write and reindex layer.
All of that is now :class:`~a2kay.services.entity_store.EntityStore`. What stayed is the
part that was never about storage:

- **graph policy** — may this type sit under that parent, and would deleting this entity
  orphan a structural child. Both answer what an entity is allowed to *be*, and both read
  composition off the ontology and containment off the graph. Neither touches a file.
- **the two normalizations a verb owes its callers** — the canonical uri for a
  ``(type, id)`` pair, and the double-escaped-body refusal, which is a wire concern: it
  exists because an agent JSON-encoded its body one time too many.

It is still a mixin because the verbs read like verbs that way, and because the concrete
router supplies the ontology and graph it reads.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any

from llm_wobble import is_double_escaped

from a2kay.core.call_context import base_visibility, current_call
from a2kay.core.entity import server_owned_frontmatter
from a2kay.core.schema import effective_fields, valid_parents
from a2kay.core.sensitivity import FULL
from a2kay.core.typed_errors import CardinalityError, ChildTypeNotPermittedError, DoubleEscapedBodyError, VersionConflictError
from a2kay.core.uri import ref as entity_ref
from a2kay.services.entity_view import current_view
from a2kay.services.link_resolution import read_view
from a2kay.services.ontology_store import require_type

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.schema import ChildCardinality, EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads
    from a2kay.services.ontology_store import OntologyStore


def reject_double_escaped(body: str | None) -> None:
    """Raise on a body that looks double-escaped; no-op otherwise."""
    if body is not None and is_double_escaped(body):
        msg = (
            "double_escaped_body: the body has escape sequences but no real line breaks, "
            "which is what a body encoded with json.dumps one time too many looks like. "
            "Pass the text itself, not its JSON encoding. If the document really is one "
            "line that spells out escape sequences, add a line break to it."
        )
        raise DoubleEscapedBodyError(msg)


def frontmatter_out(entity: Entity, graph: GraphReads, schema: EntityType | None = None) -> dict[str, Any]:
    """The profile kernel's fields as the operator's ``admin profile`` shows them: the
    effective fields with links as ``{ref, title}``, then the server-owned keys. The
    operator's view: nothing withheld."""
    fields, _defaulted = effective_fields(entity.fields, schema)
    return {**read_view(graph, str(entity.ref), schema, fields, visibility=FULL), **server_owned_frontmatter(entity)}


def conflict_current(entity: Entity, schema: EntityType | None, graph: GraphReads, visibility: Visibility) -> dict[str, Any]:
    """The current entity as a ``version_conflict`` carries it — the read's shape, JSON-safe,
    so the caller can redo its edit from the refusal without another read. Only what the
    caller may see (entity-sensitivity): an error payload is a response too."""
    return current_view(entity, schema, graph, visibility=visibility)


class EntityHelpers:
    """The graph-policy checks EntityRouter's verbs run before asking the store to write."""

    @contextlib.contextmanager
    def _conflict_carries_current(self) -> Generator[None]:
        """A ``version_conflict`` from the store leaves with ``details.current``: the
        entity as a read returns it, so the caller redoes its edit without another read.
        One place for update and delete (optimistic-concurrency)."""
        try:
            yield
        except VersionConflictError as exc:
            if exc.current is not None:
                schema = self._ontology.schemas.get(exc.current.type)
                exc.details["current"] = conflict_current(exc.current, schema, self._graph, base_visibility(current_call()))
            raise

    # Set by EntityRouter.__init__ (declared here for the mixin's type checks).
    _vault: Path
    _ontology: OntologyStore
    _graph: GraphReads
    _instance: str

    def _schema(self, type_: str) -> EntityType:
        return require_type(self._ontology.schemas, type_)

    def _uri(self, type_: str, id_: str) -> str:
        """The entity URI for ``(type, id)`` — canonical, always (ADR 0032)."""
        return str(entity_ref(type_, id_))

    def _check_composition_or_raise(self, *, child_type: str, parent_ref: str | None) -> None:
        """Block a child create the parent's composition does not permit (ADR 0027 D-6).

        No-op when there is no parent (top-level types). When the parent resolves, the
        child type MUST appear in the parent's composition (``child_type_not_permitted``,
        whose message names the parents that WOULD accept it) and, for a card-1 child,
        the parent MUST NOT already contain one (``cardinality_exceeded``, per parent).
        Runs before the store's path/id-collision check so a second card-1 child reports
        the cardinality code rather than a generic path clash.
        """
        if not parent_ref:
            return
        uri, _candidates = self._graph.resolve(parent_ref, source_type="unknown")
        if uri is None:
            return  # parent resolution / ambiguity is reported later, by the store
        parent_node = self._graph.get_node(uri)
        if parent_node is None:
            return
        parent_schema = self._ontology.schemas.get(parent_node.type)
        if parent_schema is None:
            return
        comp = parent_schema.composition()
        if child_type not in comp:
            # Self-correcting, like `UnknownTypeError`'s `registered` set (surface-hardening
            # F4): the refusal names where this child CAN go, so an agent retries from the
            # error alone instead of guessing or asking. Parents are derived from the other
            # types' compositions — a child never declares its own (ADR 0027 D-2).
            allowed = valid_parents(child_type, self._ontology.schemas.values())
            where = f"a {child_type} goes under: {', '.join(allowed)}" if allowed else f"no registered type composes {child_type}"
            msg = f"child_type_not_permitted: {child_type} under {parent_node.type} — {where}"
            raise ChildTypeNotPermittedError(
                msg,
                hint=where,
                details={"parent_type": parent_node.type, "child_type": child_type, "permitted": sorted(comp)},
            )
        _mn, mx, _rel = comp[child_type]
        # Cardinality is a DIRECT-child count (a grandchild of the same type under a
        # nested container must never count against this parent) — one-level only,
        # never the transitive default (graph-index D-D).
        if mx == 1 and any(n.type == child_type for n in self._graph.contains(uri, transitive=False)):
            msg = f"cardinality_exceeded: {parent_node.type} {uri} already holds its one {child_type}"
            raise CardinalityError(
                msg,
                details={"type": child_type, "scope": "per_parent", "limit": mx, "parent_type": parent_node.type},
            )

    def _required_referrers(self, uri: str) -> list[str]:
        """Source URIs that are structural children of ``uri`` per composition.

        Deleting a node that still contains structural children would orphan them, so
        delete is blocked (unless forced). Since child→parent relations are no longer
        declared child-side (ADR 0027 D-2), "is a structural child" is read from the
        *parent's* composition: a backlink source counts when the target type's
        composition includes the source's type.
        """
        target = self._graph.get_node(uri)
        if target is None:
            return []
        target_schema = self._ontology.schemas.get(target.type)
        composition: dict[str, ChildCardinality] = target_schema.composition() if target_schema else {}
        referrers: list[str] = []
        for edge in self._graph.backlinks(uri):
            if edge.source_uri in referrers:
                continue  # a child can link via both contained_in and frontmatter_ref
            src = self._graph.get_node(edge.source_uri)
            if src is not None and src.type in composition:
                referrers.append(edge.source_uri)
        return referrers


__all__ = ["EntityHelpers", "conflict_current", "frontmatter_out", "reject_double_escaped"]
