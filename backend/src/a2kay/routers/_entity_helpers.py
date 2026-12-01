"""What is left of :class:`a2kay.routers.entity.EntityRouter` once storage moved out.

``EntityHelpers`` was the router's path-resolution, composition, write and reindex layer.
All of that is now :class:`~a2kay.services.entity.store.EntityStore`. What stayed is the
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
import hashlib
from typing import TYPE_CHECKING, Any

from llm_wobble import is_double_escaped

from a2kay.core import version as version_
from a2kay.core.call_context import base_visibility, current_call
from a2kay.core.entity import server_owned_frontmatter
from a2kay.core.schema import children_of, effective_fields
from a2kay.core.sensitivity import FULL
from a2kay.core.typed_errors import ChildTypeNotPermittedError, DoubleEscapedBodyError, VersionConflictError
from a2kay.services.entity.view import current_view
from a2kay.services.links.resolution import read_view
from a2kay.services.ontology_store import require_type

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads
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
    """The current entity as a ``version_conflict`` carries it: the read's shape without its body, which
    is never in an error (a2kay-ba8o.25), and the body's ``body_sha256`` instead. The caller re-applies its
    field edits to the fields shown, and re-reads the body with ``read(outline)`` or a section. Only what the
    caller may see (entity-sensitivity): an error payload is a response too."""
    view = current_view(entity, schema, graph, visibility=visibility)
    body = view.pop("body", None)
    view["body_sha256"] = hashlib.sha256((body or "").encode()).hexdigest()
    return view


def _name_a_cut_token(exc: VersionConflictError) -> None:
    """A ``version`` that is a ``~part`` token with its suffix cut off is stale like any other, but the reason is
    worth saying: read(outline) hands out the token whole, and only the whole token stands for the version."""
    current = exc.details.get("current")
    version = current.get("meta", {}).get("version") if isinstance(current, dict) else None
    expected = exc.details.get("expected")
    if not isinstance(version, str) or not isinstance(expected, str) or not expected:
        return
    if version_.partial(version) == expected + version_.PARTIAL:
        exc.details["note"] = (
            f"the version sent is a {version_.PARTIAL} token without its {version_.PARTIAL}: send the token as read "
            "returned it, or re-read and send meta.version"
        )
    elif expected.endswith(version_.PARTIAL):
        exc.details["note"] = (
            f"the {version_.PARTIAL} token sent is stale: the entity changed after that read (a write of yours or a sync). "
            "`edits` take current.meta.version from this error as it stands; a whole `body` needs a fresh read with section='*'"
        )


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
                _name_a_cut_token(exc)
            raise

    # Set by EntityRouter.__init__ (declared here for the mixin's type checks).
    _vault: Path
    _ontology: OntologyStore
    _graph: GraphReads
    _instance: str

    def _schema(self, type_: str) -> EntityType:
        return require_type(self._ontology.schemas, type_)

    def _check_composition_or_raise(self, *, child_type: str, parent_ref: str | None) -> None:
        """Block a child create the child kind's ``parents`` do not permit (ADR 0027 D-6, ADR 0042 item 14).

        No-op when there is no parent (top-level types). When the parent resolves, its kind
        MUST appear in the child kind's ``parents`` (``child_type_not_permitted``, whose
        message names the parents that WOULD accept it). Runs before the store's
        path/id-collision check.
        """
        if not parent_ref:
            return
        uri, _candidates = self._graph.resolve(parent_ref, source_type="unknown")
        if uri is None:
            return  # parent resolution / ambiguity is reported later, by the store
        parent_node = self._graph.get_node(uri)
        if parent_node is None:
            return
        child_schema = self._ontology.schemas.get(child_type)
        if child_schema is None:
            return
        if parent_node.type not in child_schema.parents:
            # Self-correcting, like `UnknownTypeError`'s `registered` set (surface-hardening
            # F4): the refusal names where this child CAN go, so an agent retries from the
            # error alone instead of guessing or asking.
            allowed = sorted(child_schema.parents)
            where = f"a {child_type} goes under: {', '.join(allowed)}" if allowed else f"{child_type} declares no parents"
            # A root kind is linked to what it concerns by a field, not filed under it (a2kay-ba8o.2): say which.
            linking = [f.name for f in child_schema.fields if f.link_target == parent_node.type]
            if linking:
                fields = " / ".join(linking)
                where += f"; to link a {child_type} to a {parent_node.type}, set its {fields} field to {parent_node.type}/… (not `parent`)"
            msg = f"child_type_not_permitted: {child_type} under {parent_node.type} — {where}"
            permitted = children_of(parent_node.type, self._ontology.schemas.values())
            details: dict[str, Any] = {"parent_type": parent_node.type, "child_type": child_type, "permitted": permitted}
            if linking:
                details["linked_by"] = linking
            raise ChildTypeNotPermittedError(msg, hint=where, details=details)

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
        composition = set(children_of(target.type, self._ontology.schemas.values())) if target_schema else set()
        referrers: list[str] = []
        for edge in self._graph.backlinks(uri):
            if edge.source_uri in referrers:
                continue  # a child can link via both contained_in and frontmatter_ref
            src = self._graph.get_node(edge.source_uri)
            if src is not None and src.type in composition:
                referrers.append(edge.source_uri)
        return referrers


__all__ = ["EntityHelpers", "conflict_current", "frontmatter_out", "reject_double_escaped"]
