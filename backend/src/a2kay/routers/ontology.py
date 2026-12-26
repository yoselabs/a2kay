"""OntologyRouter — register/describe/list/update/delete types + validate one.

Per the ontology-engine spec, ``describe`` is **schema-derived** — there is
no separate description field; ``describe`` returns the schema itself. This
prevents drift between "what the type does" and "what it says it does".

Every verb goes through the shared ``OntologyStore`` so that file_pattern
collision detection and the schema → ValidationService
sync happen in one place.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from atomic_io import atomic_write_text
from pydantic import Field

from a2kay.core import constitution
from a2kay.core.entity import SERVER_OWNED, Entity

# Runtime, not TYPE_CHECKING: `EntityType.model_validate` IS the reader for a type
# definition, so the model is used here, not only named in an annotation.
from a2kay.core.field_types import type_family
from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType, FieldSpec, InlineKind, children_of
from a2kay.core.typed_errors import InvalidArgumentError, OntologyInvalidError
from a2kay.core.write_scope import WriteScope
from a2kay.routers import _base as verb
from a2kay.services.audit.middleware import audited
from a2kay.services.discovery.sections import ESCAPE_FIELDS, field_definition, required_when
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
    UiField,
    UiIncoming,
    UiKind,
    UiModel,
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
            if not f.aspects and f.name not in ESCAPE_FIELDS
        ],
        time=list(schema.time_fields),
        summary=list(schema.summary),
        unique=schema.unique_labels,
        parents=list(schema.parents),
        children=children_of(schema.name, schemas),
        on_create_emit=list(schema.on_create_emit),
        conditions=[c.model_dump(mode="json") for c in schema.conditions],
        cardinality_per_instance=schema.cardinality_per_instance,
        validation_overrides={str(k): str(v) for k, v in schema.validation_overrides.items()},
        when_to_use=schema.when_to_use,
        guidance=schema.guidance,
        body=schema.body,
        ui=_ui_hints(schema),
    )


def _ui_hints(schema: EntityType | InlineKind) -> dict[str, object] | None:
    """The kind's ``ui`` hints as written (the model is the codec), or ``None`` when it declares none."""
    return schema.ui.model_dump(mode="json", exclude_defaults=True) or None if schema.ui is not None else None


def _ui_field(spec: FieldSpec) -> UiField:
    """A field as the UI draws it: the kind of value (a list or set noted apart), where a link points, the enum and its classes."""
    family = type_family(spec.type)
    many = family.startswith(("list[", "set["))
    base = family.removesuffix("]").split("[", 1)[1] if many else family
    kinds = spec.link_kinds
    link_to = (sorted(kinds) if kinds is not None else []) if spec.link_target is not None else None
    return UiField(
        name=spec.name,
        type=base,
        many=many,
        link_to=link_to,
        enum=list(spec.allowed_values) if spec.allowed_values else None,
        classes={k: list(v) for k, v in spec.classes.items()} if spec.classes else None,
        required=spec.required,
        format=spec.ui.format if spec.ui is not None else None,
    )


def _ui_fields(schema: EntityType | InlineKind) -> list[FieldSpec]:
    """The fields a page shows: the same set ``describe`` lists (no aspect, derived or escape field)."""
    return [f for f in schema.fields if not f.aspects and f.name not in ESCAPE_FIELDS]


def _ui_model(schemas: Iterable[EntityType], inline: Iterable[InlineKind] = ()) -> UiModel:
    """The whole ontology for the web UI: each kind, and for each the fields of other kinds that link to it.

    An inline kind (an action item) is listed too, flagged: it has fields to find and show but no page.
    A projection to a different contract for a different reader, not a codec (ADR 0082)."""
    kinds = sorted(schemas, key=lambda s: s.name)
    inlines = sorted(inline, key=lambda s: s.name)
    incoming: dict[str, list[UiIncoming]] = {s.name: [] for s in (*kinds, *inlines)}
    for schema in (*kinds, *inlines):
        for spec in _ui_fields(schema):
            for target in sorted(spec.link_kinds or ()):
                if target in incoming:
                    incoming[target].append(UiIncoming(kind=schema.name, field=spec.name))
    listed = [
        UiKind(
            name=s.name,
            group=s.group,
            shape=s.shape,
            parents=list(s.parents),
            children=children_of(s.name, kinds),
            time=list(s.time_fields),
            summary=list(s.summary),
            fields=[_ui_field(f) for f in _ui_fields(s)],
            incoming=incoming[s.name],
            ui=_ui_hints(s),
        )
        for s in kinds
    ]
    listed += [
        UiKind(
            name=i.name,
            storage="inline",
            shape="leaf",
            time=list(i.time_fields),
            fields=[_ui_field(f) for f in _ui_fields(i)],
            incoming=incoming[i.name],
            ui=_ui_hints(i),
        )
        for i in inlines
    ]
    return UiModel(kinds=listed)


# Ontology CRUD is CLI-only on the MCP surface (lean-mcp-surface D-4): `intro`
# exposes the ontology to agents; register/update-type redesign is deferred. The
# methods + behavior stay for operators.
_CLI: tuple[verb.Surface, ...] = ("cli",)
#: The kinds list is a read the owner's web UI menu needs (ADR 0078); the rest of the ontology verbs stay CLI-only.
_CLI_API: tuple[verb.Surface, ...] = ("cli", "api")


class OntologyRouter(verb.Router):
    """The vault's kinds: list, describe, register and change them, and the ingestion constitution."""

    slug = "ontology"
    group_description = "The vault's kinds: list, describe, register and change them, and the ingestion constitution."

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

    @verb.read(name="ontology_list_types", surfaces=_CLI_API)
    @audited("ontology.list")
    async def list_types(self) -> list[TypeSummary]:
        """List the vault's registered kinds, each with the file pattern its entities live under."""
        return [TypeSummary(name=s.name, file_pattern=s.file_pattern, shape=s.shape) for s in self._store.schemas.values()]

    @verb.read(name="ontology_ui", surfaces=_CLI_API)
    @audited("ontology.ui")
    async def ui(self) -> UiModel:
        """Every kind as the owner's web UI draws it: fields and their types, where each link points, the time and summary
        fields, the kinds that may live under it, and the fields of other kinds that link to it (ADR 0082)."""
        return _ui_model(self._store.schemas.values(), self._store.inline_kinds.values())

    @verb.read(name="ontology_describe", surfaces=_CLI)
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

    @verb.write(name="ontology_register", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("ontology.register")
    async def register(self, *, definition: dict[str, object]) -> TypeDescription:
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

    @verb.write(name="ontology_update", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("ontology.update")
    async def update(self, *, type_: Annotated[str, Field(alias="type")], patch: dict[str, object]) -> TypeDescription:
        """Patch fields on an existing type. Full body replaces; missing keys preserved.

        A patch that makes a new kind climbs the admission ladder first: see ``register``.
        """
        existing = self._store.get(type_)
        # The merge base is the type's WRITTEN form — the same dict the `.yml` holds —
        # so a patch keys against what `describe` showed and what a human would edit.
        merged: dict[str, object] = {**existing.model_dump(mode="json", by_alias=True), **patch, "name": type_}
        self._guard_meta_schema(merged)
        new_schema = EntityType.model_validate(merged)
        self._guard_schema_consistency(new_schema)
        return await self._upsert(new_schema)

    @verb.write(name="ontology_delete_type", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("ontology.delete")
    async def delete_type(self, *, type_: Annotated[str, Field(alias="type")]) -> DeletedType:
        """Remove a kind from the vault's ontology. Its entity files stay where they are."""
        async with self._write_scope():
            self._store.delete(type_)
        return DeletedType(deleted=type_)

    @verb.write(name="ontology_constitution_set", surfaces=_CLI, destructive=True, idempotent=True)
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

    def _guard_meta_schema(self, definition: dict[str, object]) -> None:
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

    @verb.read(name="ontology_validate_type", surfaces=_CLI)
    @audited("ontology.validate_type")
    async def validate_type(
        self, *, type_: Annotated[str, Field(alias="type")], frontmatter: dict[str, object], body: str = ""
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


__all__ = ["OntologyRouter"]
