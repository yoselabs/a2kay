"""Internal helpers for :class:`a2kay.routers.entity.EntityRouter`.

Split out of ``entity.py`` to keep the verb surface focused (and under the
module SLOC budget). ``EntityHelpers`` is a mixin: it relies on the attributes
the concrete ``EntityRouter`` sets in ``__init__`` (declared below for typing),
and holds every path-resolution / write / reindex helper the verbs call.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from llm_wobble import is_double_escaped

from a2kay.core import file_pattern as fp
from a2kay.core import frontmatter_io
from a2kay.core.frontmatter_io import Document
from a2kay.core.typed_errors import NotFoundError, ValidationError
from a2kay.core.uri import EntityURI, canonical_id
from a2kay.services.entity_reader import resolve_entity_path
from a2kay.services.ontology_store import require_type
from a2kay.services.validation import Entity

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from a2kay.core.schema import ChildCardinality, EntityType
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.indexes import IndexSet
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.validation import ValidationService

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")

# A UTC date id/slug (journal-kind D-B): matched to derive {yyyy}/{mm} pattern args
# from an id like "2026-07-14" without any core file_pattern change.
# A YYYY-MM-DD *prefix*, not a whole id (call-kind): `journal` is identified by the
# date alone, `call` by the recording's UTC start instant (`2026-08-20_16-30-33Z`).
# Both thread into the same dated folder. The trailing guard keeps `2026-08-201`
# from reading as a date with a stray digit.
_DATE_ID_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?![0-9-])")


def render(text: str, context: dict[str, Any]) -> str:
    """Substitute ``{{ key }}`` placeholders from ``context`` (unknown → blank)."""
    return _PLACEHOLDER_RE.sub(lambda m: str(context.get(m.group(1), "")), text)


def is_unresolved_placeholder(value: Any) -> bool:
    """True when ``value`` is a string still carrying a ``{{ key }}`` placeholder.

    A template writes its own placeholder as a field value (``title: "{{ title }}"``).
    Such a value must never seed the render context for its own key, or the field
    renders to its own literal text instead of to what the caller supplied.
    """
    return isinstance(value, str) and _PLACEHOLDER_RE.search(value) is not None


def reject_double_escaped(body: str | None) -> None:
    """Raise on a body that looks double-escaped; no-op otherwise."""
    if body is not None and is_double_escaped(body):
        msg = (
            "double_escaped_body: the body has escape sequences but no real line breaks, "
            "which is what a body encoded with json.dumps one time too many looks like. "
            "Pass the text itself, not its JSON encoding. If the document really is one "
            "line that spells out escape sequences, add a line break to it."
        )
        raise ValidationError(
            msg,
            details={"reason": "double_escaped_body"},
        )


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class EntityHelpers:
    """Path/write/reindex helpers shared by EntityRouter's verbs."""

    # Set by EntityRouter.__init__ (declared here for the mixin's type checks).
    _vault: Path
    _ontology: OntologyStore
    _validation: ValidationService
    _graph: GraphStore
    _indexes: IndexSet
    _instance: str

    def _schema(self, type_: str) -> EntityType:
        return require_type(self._ontology.schemas, type_)

    def _uri(self, type_: str, id_: str) -> str:
        """The entity URI for ``(type, id)`` — canonical, always.

        ``canonical_id`` here is not belt-and-braces: ADR 0032 makes numeric ids
        padding-insensitive *everywhere*, and the indexer already honours it
        (:func:`~a2kay.services.graph_indexer._id_for`). Building the URI from the raw
        value let a padded id (`{n:04}` mints ``0042``, or a caller simply passes
        ``"0042"``) name a node the graph does not contain — so ``create`` returned a
        dangling URI and the graph half of its id-collision guard could never fire.
        Every read verb reaches this too, so ``read(type="adr", id="0036")`` resolves.
        """
        return str(EntityURI(type=type_, id=canonical_id(id_)))

    def _build_args(
        self,
        schema: EntityType,
        *,
        id_: str | None = None,
        slug: str | None = None,
        parent: str | None = None,
        extra: dict[str, Any],
    ) -> dict[str, Any]:
        needed = set(fp.placeholders(schema.file_pattern))
        if extra:
            # `args` fills file_pattern placeholders only (id/slug/parent_path/etc, or
            # the `parent` fallback below) — entity *content* fields (title, status, ...)
            # belong in `frontmatter`. A caller that puts content fields here would
            # otherwise have them silently dropped (fp.resolve ignores unused keys),
            # writing a corrupted document with no error at all.
            unexpected = set(extra) - needed - {"parent"}
            if unexpected:
                msg = (
                    f"args_unexpected_keys: {sorted(unexpected)} — args fills file_pattern "
                    "placeholders (id/slug/parent_path/...), not entity content; put content "
                    "fields in frontmatter instead"
                )
                raise ValidationError(
                    msg,
                    details={"reason": "args_unexpected_keys", "keys": sorted(unexpected)},
                )
        args: dict[str, Any] = {}
        if id_ is not None:
            args["id"] = id_
            args.setdefault("n", id_)
        if slug is not None:
            args["slug"] = slug
        elif id_ is not None and "slug" in needed and not ({"id", "n"} & needed):
            # A type identified purely by {slug} (no {id}/{n} placeholder) accepts an
            # id_ as its own slug too — e.g. journal, whose id AND slug are both the
            # UTC date (journal-kind D-B). No caller has to pass the same value twice.
            args["slug"] = id_
        if extra:
            args.update(extra)
        if "parent_path" in needed:
            args["parent_path"] = self._resolve_parent_path(parent or (extra or {}).get("parent"))
        # Date-derived placeholders (journal-kind D-B): {yyyy}/{mm} thread from a
        # YYYY-MM-DD id/slug — no core file_pattern change, just args the pattern
        # needs. A no-op for any pattern that does not declare {yyyy}/{mm}.
        if {"yyyy", "mm"} & needed:
            date_source = args.get("slug") or args.get("id")
            match = _DATE_ID_RE.match(str(date_source)) if date_source else None
            if match:
                args.setdefault("yyyy", match.group(1))
                args.setdefault("mm", match.group(2))
        return args

    def _check_composition_or_raise(self, *, child_type: str, parent_ref: str | None) -> None:
        """Block a child create the parent's composition does not permit (ADR 0027 D-6).

        No-op when there is no parent (top-level types). When the parent resolves,
        the child type MUST appear in the parent's composition
        (``child_type_not_permitted``) and, for a card-1 child, the parent MUST NOT
        already contain one (``cardinality_per_parent_exceeded``). Runs before the
        path/id-collision check so a second card-1 child reports the cardinality
        reason rather than a generic path clash.
        """
        if not parent_ref:
            return
        uri, _candidates = self._graph.resolve(parent_ref, source_type="unknown")
        if uri is None:
            return  # parent resolution / ambiguity is reported later by _resolve_parent_path
        parent_node = self._graph.get_node(uri)
        if parent_node is None:
            return
        parent_schema = self._ontology.schemas.get(parent_node.type)
        if parent_schema is None:
            return
        comp = parent_schema.composition()
        if child_type not in comp:
            msg = f"child_type_not_permitted: {child_type} under {parent_node.type}"
            raise ValidationError(
                msg,
                details={"reason": "child_type_not_permitted", "parent_type": parent_node.type},
            )
        _mn, mx, _rel = comp[child_type]
        # Cardinality is a DIRECT-child count (a grandchild of the same type under a
        # nested container must never count against this parent) — one-level only,
        # never the transitive default (graph-index D-D).
        if mx == 1 and any(n.type == child_type for n in self._graph.contains(uri, transitive=False)):
            msg = f"cardinality_per_parent_exceeded: {child_type} under {parent_node.type}"
            raise ValidationError(
                msg,
                details={"reason": "cardinality_per_parent_exceeded", "parent_type": parent_node.type},
            )

    def _resolve_parent_path(self, parent: str | None) -> str:
        if not parent:
            msg = "this type requires a parent (file_pattern uses {parent_path})"
            raise ValidationError(msg)
        uri, _candidates = self._graph.resolve(parent, source_type="unknown")
        if uri is None:
            msg = f"parent not found or ambiguous: {parent}"
            raise NotFoundError(msg)
        node = self._graph.get_node(uri)
        if node is None or node.path is None:
            msg = f"parent has no indexed path: {parent}"
            raise NotFoundError(msg)
        return str((self._vault / node.path).parent.relative_to(self._vault))

    def _path_for(self, schema: EntityType, args: dict[str, Any]) -> Path:
        return self._vault / fp.resolve(schema.file_pattern, args)

    def _existing_path(self, type_: str, id_: str) -> Path:
        """Find the on-disk file for ``(type, id)`` via the graph, else by pattern.

        Delegates to the shared resolver so ``entity.read`` and the
        ``kay://entity/{type}/{id}`` MCP resource cannot diverge onto different
        files (a2kay-mcp-resources)."""
        return resolve_entity_path(self._vault, self._ontology.schemas, self._graph, type_, id_)

    def _compose_document(
        self,
        schema: EntityType,
        *,
        type_: str,
        id_: str,
        frontmatter: dict[str, Any],
        body: str | None,
        params: dict[str, Any],
    ) -> Document:
        template = self._load_template(schema)
        base_fm = dict(template.frontmatter) if template else {}
        base_body = template.body if template else ""
        merged_fm = {**base_fm, **frontmatter}
        merged_fm["type"] = type_
        merged_fm["id"] = id_  # authoritative — overrides any template placeholder
        # System-managed lifecycle timestamps (entity-crud): stamp on create. Respect an
        # incoming `created` (migration seeds real provenance from the source); `updated`
        # is always "now". These are authored only here + on update, never hand-edited.
        # Stamped before the render so a template's `{{ now }}` resolves to this same
        # instant rather than to blank.
        stamp = now_iso()
        # A template field whose value is its own placeholder (`title: "{{ title }}"`)
        # must not seed the context: it would render to its own literal text, and the
        # required-field check accepts that, because `{{ title }}` is a non-empty
        # string. Dropping it leaves the key unresolved, so it blanks unless the caller
        # or a verb param supplies a real value. `params` carries the verb's own
        # arguments (`parent`), which the caller never repeats in `frontmatter`.
        context: dict[str, Any] = {k: v for k, v in merged_fm.items() if not is_unresolved_placeholder(v)}
        context["slug"] = id_
        context["now"] = stamp
        context.update({k: v for k, v in params.items() if v is not None})
        merged_fm = {k: render(v, context) if isinstance(v, str) else v for k, v in merged_fm.items()}
        merged_fm["created"] = merged_fm.get("created") or stamp
        merged_fm["updated"] = stamp
        # Expose the resolved timestamps to the BODY render context (entity-crud): a
        # companion template's body (e.g. timeline's `{{ created }}` seed) is composed
        # at the same instant as its container, so it can resolve the same stamp — the
        # frontmatter-field context above predates the stamp and must not be reused.
        body_context = {**context, "created": merged_fm["created"], "updated": merged_fm["updated"]}
        rendered_body = render(base_body if body is None else body, body_context)
        # Through the template document, so a comment a human wrote in a template
        # reaches every entity made from it — which is why it was written there.
        return (template or Document(frontmatter={}, body="")).with_frontmatter(merged_fm, body=rendered_body)

    def _load_template(self, schema: EntityType) -> Document | None:
        if not schema.template:
            return None
        tpl_path = self._vault / ".a2kay" / "templates" / schema.template
        if not tpl_path.exists():
            return None
        return frontmatter_io.read(tpl_path)

    def _companion_types(self, schema: EntityType) -> list[str]:
        """Types to auto-emit on create (depth-1 cap, ADR 0012 / ADR 0027 D-3).

        Derived from composition: every required (min>=1) card-1 child type that
        ships a template is auto-emitted. An explicit ``on_create_emit`` list is
        honored first (override) and the derivation only appends companions not
        already listed — so a type naming a companion explicitly never emits it
        twice.
        """
        types = list(schema.on_create_emit)
        for child_type, (mn, mx, _rel) in schema.composition().items():
            if mn >= 1 and mx == 1 and child_type not in types:
                comp_schema = self._ontology.schemas.get(child_type)
                if comp_schema is not None and comp_schema.template:
                    types.append(child_type)
        return types

    def _emit_companions(self, schema: EntityType, *, parent_dir: Path) -> list[str]:
        """Create derived + declared companions (depth-1 cap, ADR 0012 / 0027)."""
        emitted: list[str] = []
        parent_path_rel = str(parent_dir.relative_to(self._vault))
        for companion_type in self._companion_types(schema):
            comp_schema = self._ontology.schemas.get(companion_type)
            if comp_schema is None:
                continue
            comp_path = self._path_for(comp_schema, {"parent_path": parent_path_rel, "id": parent_dir.name, "slug": parent_dir.name})
            if comp_path.exists():
                continue
            comp_doc = self._compose_document(comp_schema, type_=companion_type, id_=parent_dir.name, frontmatter={}, body=None, params={})
            frontmatter_io.write(comp_path, comp_doc)
            emitted.append(str(comp_path.relative_to(self._vault)))
        return emitted

    def _validate_or_raise(self, type_: str, doc: Document) -> None:
        result = self._validation.validate_entity(Entity.from_document(type_, doc))
        if result.is_block:
            reason = result.errors[0].reason if result.errors else "validation_block"
            raise ValidationError(f"{result.errors[0].check}:{reason}" if result.errors else reason, details={"reason": reason})

    def _rewrite_declared_type(self, new_path: Path) -> None:
        """Rewrite the declared ``type:`` frontmatter to the new path-inferred type.

        Called after a ``move`` re-resolves the path (the type may change). The
        path stays authoritative (``file_pattern.identify_type`` derives the type
        for read/index); this only keeps the OKF-readable declared mirror in sync,
        so a later validation pass never trips ``type_mismatch``. A no-op when the
        path resolves to no registered type or the stored value already agrees.
        """
        if not new_path.is_file():
            return
        rel = str(new_path.relative_to(self._vault))
        try:
            doc = frontmatter_io.read(new_path)
        except frontmatter_io.FrontmatterError:
            return
        # Infer purely from the PATH: drop the stored ``type`` hint so a stale
        # declaration cannot bias identification back onto its own value (path wins).
        fm_without_hint = {k: v for k, v in doc.frontmatter.items() if k != "type"}
        identified = fp.identify_type(rel, fm_without_hint, self._ontology.schemas)
        if identified is None:
            return
        inferred_type = identified[0]
        if doc.frontmatter.get("type") == inferred_type:
            return
        updated = {**doc.frontmatter, "type": inferred_type}
        frontmatter_io.write(new_path, doc.with_frontmatter(updated))

    def _relocate(self, schema: EntityType, old_path: Path, new_path: Path) -> None:
        """Move ``old_path`` to ``new_path``, moving the owning directory for a
        container so nested children travel with it. Cross-device renames fall
        back to copy+delete.

        What moves is decided by the type's shape, never by the two paths. The
        filename test this replaced — ``old_path.name == new_path.name and
        old_dir != new_dir`` — is always true under ``move``, which is
        id-preserving, so a ``{parent_path}``-rooted LEAF looked folder-rooted and
        the directory it merely shares with its siblings was moved instead of the
        file. ``effective_shape`` reads the declared ``shape`` or infers it from
        ``file_pattern``, and ``{parent_path}`` never makes a container: it is the
        parent's path, not this node's identity.
        """
        src, dst = (old_path.parent, new_path.parent) if schema.effective_shape() == "container" else (old_path, new_path)
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            src.replace(dst)
        except OSError:  # cross-device — copy then remove, leaving an audit trail
            import shutil  # noqa: PLC0415 — only needed on the rare cross-device path

            if src.is_dir():
                shutil.copytree(src, dst)
                shutil.rmtree(src)
            else:
                shutil.copy2(src, dst)
                src.unlink()

    def _required_referrers(self, uri: str) -> list[str]:
        """Source URIs that are structural children of ``uri`` per composition.

        Deleting a node that still contains structural children would orphan
        them, so delete is blocked (unless forced). Since child→parent relations
        are no longer declared child-side (ADR 0027 D-2), "is a structural child"
        is read from the *parent's* composition: a backlink source counts when
        the target type's composition includes the source's type.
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

    def _refresh(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> None:
        """Bring every derived model up to date after a write, then retry pending refs.

        One call, so a verb cannot refresh the graph and forget search (or the
        reverse — ``projection_status`` is a node column, and the writers that only
        touched search left the projection queue blind). ``IndexSet`` decides which
        models exist; this only names the paths the write touched.
        """
        self._indexes.apply(changed=changed, removed=removed)
        # A just-indexed entity may be the target a stored link was waiting for, so
        # re-attempt the unresolved ones. Not indexing — it needs the validator — so
        # it stays here rather than behind ``Index``.
        for edge in self._graph.broken_refs():
            if edge.target_name_text:
                uri, _ = self._graph.resolve(edge.target_name_text, source_type="unknown")
                if uri:
                    self._validation.resolve_pending(edge.target_name_text, uri)


__all__ = ["EntityHelpers", "is_unresolved_placeholder", "now_iso", "reject_double_escaped", "render"]
