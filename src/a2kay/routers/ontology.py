"""OntologyRouter — register/describe/list/update/delete kinds + validate one.

Per the ontology-engine spec, ``describe`` is **schema-derived** — there is
no separate description field; ``describe`` returns the schema itself. This
prevents drift between "what the kind does" and "what it says it does".

Every verb goes through the shared ``OntologyStore`` so that file_pattern
collision detection, template existence, and the schema → ValidationService
sync happen in one place.
"""

from __future__ import annotations

from typing import Any

import a2kit

from a2kay.core.audit_middleware import audited
from a2kay.core.meta_schema import validate_kind_definition
from a2kay.core.schema import KindSchema
from a2kay.core.typed_errors import ValidationError
from a2kay.routers.responses import (
    CheckEntry,
    DeletedKind,
    FieldDescription,
    KindDescription,
    KindValidation,
    RelationDescription,
)
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService, schema_findings


def _describe(schema: KindSchema) -> KindDescription:
    """Build the schema-derived description model from a KindSchema."""
    return KindDescription(
        name=schema.name,
        file_pattern=schema.file_pattern,
        shape=schema.effective_shape(),
        template=schema.template,
        fields=[
            FieldDescription(
                name=f.name,
                type=f.type,
                required=f.required,
                description=f.description,
                widget_hint=f.widget_hint,
                enum=list(f.enum) if f.enum is not None else None,
            )
            for f in schema.fields
        ],
        required_relations=[RelationDescription(name=r.name, kind=r.kind, cardinality=r.cardinality) for r in schema.required_relations],
        allowed_relations=[RelationDescription(name=r.name, kind=r.kind, cardinality=r.cardinality) for r in schema.allowed_relations],
        on_create_emit=list(schema.on_create_emit),
        allowed_conversions=list(schema.allowed_conversions),
        cardinality_per_instance=schema.cardinality_per_instance,
        validation_overrides={str(k): str(v) for k, v in schema.validation_overrides.items()},
        display_priority=list(schema.display_priority),
    )


# Ontology CRUD is CLI-only on the MCP surface (lean-mcp-surface D-4): `intro`
# exposes the ontology to agents; register/update-kind redesign is deferred. The
# methods + behavior stay for operators.
_CLI: tuple[str, ...] = ("cli",)


class OntologyRouter(a2kit.Router):
    slug = "ontology"

    def __init__(self, store: OntologyStore, validation: ValidationService) -> None:
        super().__init__()
        self._store = store
        self._validation = validation
        self.audit = None  # set by app wiring if audit is enabled

    # --- list/describe (read) --------------------------------------------

    @a2kit.list_("name", "file_pattern", "has_template", surfaces=_CLI)
    @audited("ontology.list")
    async def list_kinds(self) -> list[dict[str, Any]]:
        return [
            {
                "name": s.name,
                "file_pattern": s.file_pattern,
                "has_template": s.template is not None,
            }
            for s in self._store.schemas.values()
        ]

    @a2kit.read(surfaces=_CLI)
    @audited("ontology.describe")
    async def describe(self, *, kind: str) -> KindDescription:
        """Return the schema as a model. Spec: schema IS the description."""
        return _describe(self._store.get(kind))

    # --- register/update/delete (write) ----------------------------------

    @a2kit.write(surfaces=_CLI)
    @audited("ontology.register")
    async def register(self, *, definition: dict[str, Any]) -> KindDescription:
        """Create or replace a kind.

        ``definition`` is the same dict shape ``describe`` returns. (Named
        ``definition``, not ``schema`` — the CLI reserves ``--schema``.)
        file_pattern collisions raise; template-not-found raises; cardinality
        fields are passed through unchanged.
        """
        self._guard_meta_schema(definition)
        new_schema = _dict_to_schema(definition)
        self._guard_schema_consistency(new_schema)
        self._store.upsert(new_schema)
        self._validation.register(new_schema)
        return _describe(new_schema)

    @a2kit.write(surfaces=_CLI)
    @audited("ontology.update")
    async def update(self, *, kind: str, patch: dict[str, Any]) -> KindDescription:
        """Patch fields on an existing kind. Full body replaces; missing keys preserved."""
        existing = self._store.get(kind)
        merged: dict[str, Any] = {**_schema_to_dict(existing), **patch, "name": kind}
        self._guard_meta_schema(merged)
        new_schema = _dict_to_schema(merged)
        self._guard_schema_consistency(new_schema)
        self._store.upsert(new_schema)
        self._validation.register(new_schema)
        return _describe(new_schema)

    @a2kit.write(surfaces=_CLI)
    @audited("ontology.delete")
    async def delete_kind(self, *, kind: str) -> DeletedKind:
        self._store.delete(kind)
        self._validation.deregister(kind)
        return DeletedKind(deleted=kind)

    def _guard_meta_schema(self, definition: dict[str, Any]) -> None:
        """Block a register/update whose kind definition violates the meta-schema
        (unknown ``type`` token, malformed ``fields`` entry, non-array/empty ``enum``,
        bad cardinality token). Change 2 (design D-3). The meta-schema is packaged, so
        this invariant cannot be weakened by a vault."""
        reasons = validate_kind_definition(definition)
        if reasons:
            raise ValidationError(
                f"malformed_schema: {reasons[0]}",
                details={"reason": "malformed_schema", "violations": reasons},
            )

    def _guard_schema_consistency(self, new_schema: KindSchema) -> None:
        """Block a register/update whose *own* kind has a ``file_pattern`` that
        contradicts its cardinality/shape (ADR 0027 D-5). This is the only
        hard-block on the ontology write path: it is self-contained and has an
        explicit spec scenario.

        A *composition* entry naming a not-yet-registered child kind is NOT
        blocked here — that would forbid registering a parent before its children
        (a supported incremental-authoring flow). Such references surface as
        warnings via ``graph.validate_vault`` (design D-6, resolving the spec's
        block-vs-warn clause in favor of its concrete validate_vault scenario).
        """
        candidate = {**self._store.schemas, new_schema.name: new_schema}
        offending = [f for f in schema_findings(candidate) if f.kind == new_schema.name and f.check == "pattern_cardinality_mismatch"]
        if offending:
            first = offending[0]
            raise ValidationError(
                f"{first.check}: {first.reason}",
                details={"reason": "pattern_cardinality_mismatch", "check": first.check},
            )

    # --- validation helper -----------------------------------------------

    @a2kit.read(surfaces=_CLI)
    @audited("ontology.validate_kind")
    async def validate_kind(self, *, kind: str, frontmatter: dict[str, Any], body: str = "") -> KindValidation:
        """Validate a frontmatter+body pair against the kind's schema (no write)."""
        result = self._validation.validate_entity(kind=kind, frontmatter=frontmatter, body=body)
        return KindValidation(
            severity=result.severity,
            warnings=[CheckEntry(check=w.check, reason=w.reason) for w in result.warnings],
            errors=[CheckEntry(check=e.check, reason=e.reason) for e in result.errors],
        )

    tools = (
        list_kinds,
        describe,
        register,
        update,
        delete_kind,
        validate_kind,
    )


# --- codec helpers reused from OntologyStore (kept local to avoid circular) --


def _schema_to_dict(schema: KindSchema) -> dict[str, Any]:
    from a2kay.services.ontology_store import _to_yaml  # noqa: PLC0415 — internal codec

    return _to_yaml(schema)


def _dict_to_schema(raw: dict[str, Any]) -> KindSchema:
    from a2kay.services.ontology_store import _from_yaml  # noqa: PLC0415 — internal codec

    return _from_yaml(raw)


__all__ = ["OntologyRouter"]
