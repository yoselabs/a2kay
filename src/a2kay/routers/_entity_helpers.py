"""Internal helpers for :class:`a2kay.routers.entity.EntityRouter`.

Split out of ``entity.py`` to keep the verb surface focused (and under the
a2kit SLOC budget). ``EntityHelpers`` is a mixin: it relies on the attributes
the concrete ``EntityRouter`` sets in ``__init__`` (declared below for typing),
and holds every path-resolution / write / reindex helper the verbs call.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core import file_pattern as fp
from a2kay.core import frontmatter_io
from a2kay.core.frontmatter_io import Document
from a2kay.core.typed_errors import NotFoundError, ValidationError
from a2kay.core.uri import EntityURI
from a2kay.services.entity_reader import resolve_entity_path
from a2kay.services.graph_indexer import index_vault
from a2kay.services.validation import EntityRef

if TYPE_CHECKING:
    from a2kay.core.schema import KindSchema
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.validation import ValidationService

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


def render(text: str, context: dict[str, Any]) -> str:
    """Substitute ``{{ key }}`` placeholders from ``context`` (unknown → blank)."""
    return _PLACEHOLDER_RE.sub(lambda m: str(context.get(m.group(1), "")), text)


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class EntityHelpers:
    """Path/write/reindex helpers shared by EntityRouter's verbs."""

    # Set by EntityRouter.__init__ (declared here for the mixin's type checks).
    _vault: Path
    _ontology: OntologyStore
    _validation: ValidationService
    _graph: GraphStore
    _instance: str

    def _schema(self, kind: str) -> KindSchema:
        schema = self._ontology.schemas.get(kind)
        if schema is None:
            raise NotFoundError(f"kind not registered: {kind}")
        return schema

    def _uri(self, kind: str, id: str) -> str:
        return str(EntityURI(kind=kind, id=id))

    def _numeric_width(self, schema: KindSchema) -> int | None:
        for ph in fp._parse(schema.file_pattern):
            if ph.name in {"id", "n"} and ph.width:
                return ph.width
        return None

    def _build_args(
        self,
        schema: KindSchema,
        *,
        id: str | None = None,
        slug: str | None = None,
        parent: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {}
        if id is not None:
            args["id"] = id
            args.setdefault("n", id)
        if slug is not None:
            args["slug"] = slug
        if extra:
            args.update(extra)
        needed = set(fp.placeholders(schema.file_pattern))
        if "parent_path" in needed:
            args["parent_path"] = self._resolve_parent_path(parent or (extra or {}).get("parent"))
        return args

    def _check_composition_or_raise(self, *, child_kind: str, parent_ref: str | None) -> None:
        """Block a child create the parent's composition does not permit (ADR 0027 D-6).

        No-op when there is no parent (top-level kinds). When the parent resolves,
        the child kind MUST appear in the parent's composition
        (``child_kind_not_permitted``) and, for a card-1 child, the parent MUST NOT
        already contain one (``cardinality_per_parent_exceeded``). Runs before the
        path/id-collision check so a second card-1 child reports the cardinality
        reason rather than a generic path clash.
        """
        if not parent_ref:
            return
        uri, _candidates = self._graph.resolve(parent_ref, source_kind="unknown")
        if uri is None:
            return  # parent resolution / ambiguity is reported later by _resolve_parent_path
        parent_node = self._graph.get_node(uri)
        if parent_node is None:
            return
        parent_schema = self._ontology.schemas.get(parent_node.kind)
        if parent_schema is None:
            return
        comp = parent_schema.composition()
        if child_kind not in comp:
            raise ValidationError(
                f"child_kind_not_permitted: {child_kind} under {parent_node.kind}",
                details={"reason": "child_kind_not_permitted", "parent_kind": parent_node.kind},
            )
        _mn, mx, _rel = comp[child_kind]
        if mx == 1 and any(n.kind == child_kind for n in self._graph.contains(uri)):
            raise ValidationError(
                f"cardinality_per_parent_exceeded: {child_kind} under {parent_node.kind}",
                details={"reason": "cardinality_per_parent_exceeded", "parent_kind": parent_node.kind},
            )

    def _resolve_parent_path(self, parent: str | None) -> str:
        if not parent:
            raise ValidationError("this kind requires a parent (file_pattern uses {parent_path})")
        uri, _candidates = self._graph.resolve(parent, source_kind="unknown")
        if uri is None:
            raise NotFoundError(f"parent not found or ambiguous: {parent}")
        node = self._graph.get_node(uri)
        if node is None or node.path is None:
            raise NotFoundError(f"parent has no indexed path: {parent}")
        return str((self._vault / node.path).parent.relative_to(self._vault))

    def _path_for(self, schema: KindSchema, args: dict[str, Any]) -> Path:
        return self._vault / fp.resolve(schema.file_pattern, args)

    def _existing_path(self, kind: str, id: str) -> Path:
        """Find the on-disk file for ``(kind, id)`` via the graph, else by pattern.

        Delegates to the shared resolver so ``entity.read`` and the
        ``kay://entity/{kind}/{id}`` MCP resource cannot diverge onto different
        files (a2kay-mcp-resources)."""
        return resolve_entity_path(self._vault, self._ontology.schemas, self._graph, kind, id)

    def _compose_document(
        self,
        schema: KindSchema,
        *,
        kind: str,
        entity_id: str,
        frontmatter: dict[str, Any] | None,
        body: str | None,
    ) -> Document:
        template = self._load_template(schema)
        base_fm = dict(template.frontmatter) if template else {}
        base_body = template.body if template else ""
        merged_fm = {**base_fm, **(frontmatter or {})}
        merged_fm["kind"] = kind
        merged_fm["id"] = entity_id  # authoritative — overrides any template placeholder
        context = {**merged_fm, "slug": entity_id}
        merged_fm = {k: render(v, context) if isinstance(v, str) else v for k, v in merged_fm.items()}
        rendered_body = render(base_body if body is None else body, context)
        return Document(frontmatter=merged_fm, body=rendered_body)

    def _load_template(self, schema: KindSchema) -> Document | None:
        if not schema.template:
            return None
        tpl_path = self._vault / ".a2kay" / "templates" / schema.template
        if not tpl_path.exists():
            return None
        return frontmatter_io.read(tpl_path)

    def _companion_kinds(self, schema: KindSchema) -> list[str]:
        """Kinds to auto-emit on create (depth-1 cap, ADR 0012 / ADR 0027 D-3).

        Derived from composition: every required (min>=1) card-1 child kind that
        ships a template is auto-emitted. An explicit ``on_create_emit`` list is
        honored first (override) and the derivation only appends companions not
        already listed — so a kind naming a companion explicitly never emits it
        twice.
        """
        kinds = list(schema.on_create_emit)
        for child_kind, (mn, mx, _rel) in schema.composition().items():
            if mn >= 1 and mx == 1 and child_kind not in kinds:
                comp_schema = self._ontology.schemas.get(child_kind)
                if comp_schema is not None and comp_schema.template:
                    kinds.append(child_kind)
        return kinds

    def _emit_companions(self, schema: KindSchema, *, parent_dir: Path) -> list[str]:
        """Create derived + declared companions (depth-1 cap, ADR 0012 / 0027)."""
        emitted: list[str] = []
        parent_path_rel = str(parent_dir.relative_to(self._vault))
        for companion_kind in self._companion_kinds(schema):
            comp_schema = self._ontology.schemas.get(companion_kind)
            if comp_schema is None:
                continue
            comp_path = self._path_for(comp_schema, {"parent_path": parent_path_rel, "id": parent_dir.name, "slug": parent_dir.name})
            if comp_path.exists():
                continue
            comp_doc = self._compose_document(comp_schema, kind=companion_kind, entity_id=parent_dir.name, frontmatter=None, body=None)
            frontmatter_io.write(comp_path, comp_doc)
            emitted.append(str(comp_path.relative_to(self._vault)))
        return emitted

    def _validate_or_raise(self, kind: str, doc: Document) -> None:
        result = self._validation.validate_entity(kind=kind, frontmatter=doc.frontmatter, body=doc.body)
        if result.is_block:
            reason = result.errors[0].reason if result.errors else "validation_block"
            raise ValidationError(f"{result.errors[0].check}:{reason}" if result.errors else reason, details={"reason": reason})

    def _relocate(self, old_path: Path, new_path: Path) -> None:
        """Move ``old_path`` to ``new_path``, renaming the owning directory for
        folder-rooted entities so nested children travel with it. Cross-device
        renames fall back to copy+delete.
        """
        old_dir, new_dir = old_path.parent, new_path.parent
        folder_rooted = old_path.name == new_path.name and old_dir != new_dir
        src, dst = (old_dir, new_dir) if folder_rooted else (old_path, new_path)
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

    def _rewrite_referrers(self, old_uri: str, *, old_id: str, new_id: str) -> list[str]:
        """Rewrite referrer frontmatter values pointing at the old id → new id."""
        rewritten: list[str] = []
        for edge in self._graph.backlinks(old_uri):
            src_node = self._graph.get_node(edge.source_uri)
            if src_node is None or src_node.path is None:
                continue
            src_path = self._vault / src_node.path
            if not src_path.exists():
                continue
            doc = frontmatter_io.read(src_path)
            changed = False
            for key, val in list(doc.frontmatter.items()):
                if val == old_id:
                    doc.frontmatter[key] = new_id
                    changed = True
                elif isinstance(val, list) and old_id in val:
                    doc.frontmatter[key] = [new_id if v == old_id else v for v in val]
                    changed = True
            if changed:
                frontmatter_io.write(src_path, doc)
                rewritten.append(src_node.path)
        return rewritten

    def _required_referrers(self, uri: str) -> list[str]:
        """Source URIs that are structural children of ``uri`` per composition.

        Deleting a node that still contains structural children would orphan
        them, so delete is blocked (unless forced). Since child→parent relations
        are no longer declared child-side (ADR 0027 D-2), "is a structural child"
        is read from the *parent's* composition: a backlink source counts when
        the target kind's composition includes the source's kind.
        """
        target = self._graph.get_node(uri)
        if target is None:
            return []
        target_schema = self._ontology.schemas.get(target.kind)
        composition = target_schema.composition() if target_schema else {}
        referrers: list[str] = []
        for edge in self._graph.backlinks(uri):
            if edge.source_uri in referrers:
                continue  # a child can link via both contained_in and frontmatter_ref
            src = self._graph.get_node(edge.source_uri)
            if src is not None and src.kind in composition:
                referrers.append(edge.source_uri)
        return referrers

    def _reindex(self) -> None:
        index_vault(self._vault, self._ontology.schemas, self._graph)
        for edge in self._graph.broken_refs():
            if edge.target_name_text:
                uri, _ = self._graph.resolve(edge.target_name_text, source_kind="unknown")
                if uri:
                    self._validation.resolve_pending(EntityRef(uri=uri, kind="", id=edge.target_name_text))


__all__ = ["EntityHelpers", "now_iso", "render"]
