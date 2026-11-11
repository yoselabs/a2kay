"""OntologyRouter — register/describe/list/update/delete types + validate one.

Per the ontology-engine spec, ``describe`` is **schema-derived** — there is
no separate description field; ``describe`` returns the schema itself. This
prevents drift between "what the type does" and "what it says it does".

Every verb goes through the shared ``OntologyStore`` so that file_pattern
collision detection and the schema → ValidationService
sync happen in one place.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Any

from atomic_io import atomic_write_text
from pydantic import Field

from a2kay.core import constitution
from a2kay.core.entity import SERVER_OWNED, Entity
from a2kay.core.meta_schema import validate_type_definition

# Runtime, not TYPE_CHECKING: `EntityType.model_validate` IS the reader for a type
# definition, so the model is used here, not only named in an annotation.
from a2kay.core.schema import EntityType, children_of
from a2kay.core.typed_errors import InvalidArgumentError, OntologyInvalidError
from a2kay.core.write_scope import WriteScope
from a2kay.routers import _base as verb
from a2kay.services.audit_middleware import audited
from a2kay.services.discovery import ESCAPE_FIELDS, field_definition, required_when
from a2kay.services.validation import ValidationService, schema_findings
from a2kay.wire.models import (
    CheckEntry,
    ConstitutionSetResult,
    DeletedType,
    HandleView,
    IdView,
    TypeDescription,
    TypeSummary,
    TypeValidation,
)

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from a2kay.services.ontology_store import OntologyStore


def _describe(schema: EntityType, schemas: Iterable[EntityType]) -> TypeDescription:
    """Build the schema-derived description model from an EntityType.

    Deliberately NOT ``TypeDescription.model_validate(schema.model_dump())``, even
    though the shapes nearly match. This is a projection to a different contract for
    a different reader, not a codec.
    """
    return TypeDescription(
        name=schema.name,
        id=IdView(type=schema.id.type),
        handle=HandleView(format=schema.handle.format, scope=schema.handle.scope) if schema.handle is not None else None,
        file_pattern=schema.file_pattern,
        root_pattern=schema.root_pattern,
        shape=schema.shape,
        fields=[
            field_definition(f, required_when=required_when(schema, f.name))
            for f in schema.fields
            if not f.aspects and not f.derived and f.name not in ESCAPE_FIELDS
        ],
        time=list(schema.time_fields),
        summary=list(schema.summary),
        unique=list(schema.unique),
        parents=list(schema.parents),
        children=children_of(schema.name, schemas),
        on_create_emit=list(schema.on_create_emit),
        conditions=[c.model_dump(mode="json") for c in schema.conditions],
        cardinality_per_instance=schema.cardinality_per_instance,
        validation_overrides={str(k): str(v) for k, v in schema.validation_overrides.items()},
        when_to_use=schema.when_to_use,
        guidance=schema.guidance,
        body=schema.body,
    )


# Ontology CRUD is CLI-only on the MCP surface (lean-mcp-surface D-4): `intro`
# exposes the ontology to agents; register/update-type redesign is deferred. The
# methods + behavior stay for operators.
_CLI: tuple[verb.Surface, ...] = ("cli",)
#: The kinds list is a read the owner's web UI menu needs (ADR 0078); the rest of the ontology verbs stay CLI-only.
_CLI_API: tuple[verb.Surface, ...] = ("cli", "api")


class OntologyRouter(verb.Router):
    """The vault's kinds: list, describe, register and change them, and the ingestion constitution."""

    slug = "ontology"

    def __init__(
        self,
        store: OntologyStore,
        validation: ValidationService,
        constitution_path: Path | None = None,
        write_scope: WriteScope | None = None,
    ) -> None:
        """``validation`` must read ``store`` (``ValidationService(schemas=store)``): a type
        written here is validated from the next call on with nothing to re-register.
        ``constitution_path`` is the vault's own constitution (the owner's rules); ``None`` means none."""
        super().__init__()
        self._store = store
        self._validation = validation
        self._constitution_path = constitution_path
        # Kind definitions are vault files: their writes serialize with every other write
        # and are committed like them (server-owned-history D1).
        self._write_scope = write_scope or WriteScope()

    # --- list/describe (read) --------------------------------------------

    @verb.list_(surfaces=_CLI_API)
    @audited("ontology.list")
    async def list_types(self) -> list[TypeSummary]:
        """List the vault's registered kinds, each with the file pattern its entities live under."""
        return [TypeSummary(name=s.name, file_pattern=s.file_pattern, shape=s.shape) for s in self._store.schemas.values()]

    @verb.read(surfaces=_CLI)
    @audited("ontology.describe")
    async def describe(self, *, type_: Annotated[str, Field(alias="type")]) -> TypeDescription:
        """Return the schema as a model. Spec: schema IS the description.

        Also carries the ingestion-constitution slice relevant to this type: the
        `global` rules + any scoped section whose heading matches a field this type
        declares — the write-time delivery of the rules an ingest must apply.
        """
        schema = self._store.get(type_)
        described = _describe(schema, self._store.schemas.values())
        described.constitution = self._constitution_for(schema)
        return described

    def _constitution_for(self, schema: EntityType) -> str | None:
        """The constitution slice for ``schema``: `global` + sections whose heading
        matches a declared field name, the installed plugins' first, then the vault's own (ADR 0056)."""
        parsed = constitution.plugin_rules(self._store.installed_plugins())
        if self._constitution_path is not None:
            parsed = parsed.then(constitution.read(self._constitution_path))
        if parsed.is_empty:
            return None
        parts = [*([parsed.global_body] if parsed.global_body else []), *parsed.scoped_to({f.name for f in schema.fields})]
        return "\n\n".join(parts) or None

    # --- register/update/delete (write) ----------------------------------

    @verb.write(surfaces=_CLI)
    @audited("ontology.register")
    async def register(self, *, definition: dict[str, Any]) -> TypeDescription:
        """Create or replace a type.

        ``definition`` is the same dict shape ``describe`` returns. (Named
        ``definition``, not ``schema`` — the CLI reserves ``--schema``.)
        file_pattern collisions raise; cardinality
        fields are passed through unchanged.

        Before adding a kind, climb the admission ladder: a new idea lands on the lowest rung that holds it.

        1. A field value or tag: a state, a role, a purpose.
        2. A list that declares its item fields: groceries, bicycles.
        3. An aspect of an existing kind: the plugin's own prefixed fields on that kind's entity.
        4. A kind.

        A kind must pass three gates: it stays for the instance's whole life; a question an agent must answer
        needs it; it differs from its nearest kind by what it is, not by purpose or owner. And it needs one
        reason: another kind links to it as itself; the engine enforces something only it has; agents would
        misfile it otherwise. Name the kind's ``group`` (the plugin says what each group is for) and, if agents
        ask it the same question often, up to three ``routes``: ``{ask, verb, args}`` calls the contract test runs.
        """
        self._guard_meta_schema(definition)
        new_schema = EntityType.model_validate(definition)
        self._guard_schema_consistency(new_schema)
        return await self._upsert(new_schema)

    @verb.write(surfaces=_CLI)
    @audited("ontology.update")
    async def update(self, *, type_: Annotated[str, Field(alias="type")], patch: dict[str, Any]) -> TypeDescription:
        """Patch fields on an existing type. Full body replaces; missing keys preserved.

        A patch that makes a new kind climbs the admission ladder first: see ``register``.
        """
        existing = self._store.get(type_)
        # The merge base is the type's WRITTEN form — the same dict the `.yml` holds —
        # so a patch keys against what `describe` showed and what a human would edit.
        merged: dict[str, Any] = {**existing.model_dump(mode="json", by_alias=True), **patch, "name": type_}
        self._guard_meta_schema(merged)
        new_schema = EntityType.model_validate(merged)
        self._guard_schema_consistency(new_schema)
        return await self._upsert(new_schema)

    @verb.write(surfaces=_CLI)
    @audited("ontology.delete")
    async def delete_type(self, *, type_: Annotated[str, Field(alias="type")]) -> DeletedType:
        """Remove a kind from the vault's ontology. Its entity files stay where they are."""
        async with self._write_scope():
            self._store.delete(type_)
        return DeletedType(deleted=type_)

    @verb.write(surfaces=_CLI)
    @audited("ontology.constitution_set", redact=("body",))
    async def constitution_set(self, *, body: str) -> ConstitutionSetResult:
        """Replace the vault's own constitution with `body`: the owner's rules, sent after the shipped ones (CLI only).

        Written inside the write scope, so it is committed like any vault write. A body equal
        to the stored text writes nothing and says so.
        """
        path = self._constitution_path
        if path is None:
            msg = "invalid_argument: this vault has no constitution path"
            raise InvalidArgumentError(msg, details={"argument": "body"})
        async with self._write_scope():
            if path.exists() and path.read_text(encoding="utf-8") == body:
                return ConstitutionSetResult(changed=False)
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(path, body)
            WriteScope.touched(str(path))
        return ConstitutionSetResult(changed=True)

    async def _upsert(self, schema: EntityType) -> TypeDescription:
        """Store the type and describe what the store holds — the type with its
        inline-kind fields expanded. Validation reads the store, so it sees it too."""
        async with self._write_scope():
            self._store.upsert(schema)
        return _describe(self._store.get(schema.name), self._store.schemas.values())

    def _guard_meta_schema(self, definition: dict[str, Any]) -> None:
        """Block a register/update whose type definition violates the meta-schema
        (unknown ``type`` token, malformed ``fields`` entry, non-array/empty ``enum``,
        bad cardinality token). Change 2 (design D-3). The meta-schema is packaged, so
        this invariant cannot be weakened by a vault."""
        reasons = validate_type_definition(definition)
        if reasons:
            msg = f"malformed_schema: {reasons[0]}"
            raise OntologyInvalidError(
                msg,
                details={"type": definition.get("name"), "check": "malformed_schema", "violations": reasons},
            )

    def _guard_schema_consistency(self, new_schema: EntityType) -> None:
        """Block a register/update whose *own* type has a ``file_pattern`` that
        contradicts its cardinality (ADR 0027 D-5) or its declared ``shape`` (ADR 0052).
        Both are self-contained: they read only the kind being written.

        A *composition* entry naming a not-yet-registered child type is NOT
        blocked here — that would forbid registering a parent before its children
        (a supported incremental-authoring flow). Such references surface as
        warnings via ``graph.validate_vault`` (design D-6, resolving the spec's
        block-vs-warn clause in favor of its concrete validate_vault scenario).
        """
        candidate = {**self._store.schemas, new_schema.name: new_schema}
        # A declared shape the pattern contradicts is the kind's author and its file disagreeing (ADR 0052): refused
        # here, where the kind is written, never on an entity write. A hand-edited kind file stays the doctor's warning.
        refused = {"pattern_cardinality_mismatch", "schema_shape_mismatch"}
        offending = [f for f in schema_findings(candidate) if f.type_ == new_schema.name and f.check in refused]
        if offending:
            first = offending[0]
            msg = f"{first.check}: {first.reason}"
            raise OntologyInvalidError(
                msg,
                details={"type": new_schema.name, "check": first.check},
            )

    # --- validation helper -----------------------------------------------

    @verb.read(surfaces=_CLI)
    @audited("ontology.validate_type")
    async def validate_type(
        self, *, type_: Annotated[str, Field(alias="type")], frontmatter: dict[str, Any], body: str = ""
    ) -> TypeValidation:
        """Validate a frontmatter+body pair against the type's schema (no write)."""
        result = self._validation.validate_entity(
            Entity(type=type_, fields={k: v for k, v in frontmatter.items() if k not in SERVER_OWNED}, body=body)
        )
        return TypeValidation(
            severity=result.severity,
            warnings=[CheckEntry(check=w.check, reason=w.reason) for w in result.warnings],
            errors=[CheckEntry(check=e.check, reason=e.reason) for e in result.errors],
        )

    tools = (
        list_types,
        describe,
        register,
        update,
        delete_type,
        validate_type,
        constitution_set,
    )


__all__ = ["OntologyRouter"]
