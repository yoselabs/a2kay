from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from atomic_io import atomic_write_text
from pydantic import Field

from a2kay.core.entity import SERVER_OWNED, Entity
from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.schema import EntityType, FieldSpec, InlineKind, children_of
from a2kay.core.schema.field_types import type_family
from a2kay.core.typed_errors import InvalidArgumentError, OntologyInvalidError
from a2kay.core.vault import constitution
from a2kay.core.writes.write_scope import WriteScope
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
    return schema.ui.model_dump(mode="json", exclude_defaults=True) or None if schema.ui is not None else None


def _ui_field(spec: FieldSpec) -> UiField:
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
    return [f for f in schema.fields if not f.aspects and f.name not in ESCAPE_FIELDS]


def _ui_model(schemas: Iterable[EntityType], inline: Iterable[InlineKind] = ()) -> UiModel:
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


_CLI: tuple[verb.Surface, ...] = ("cli",)
_CLI_API: tuple[verb.Surface, ...] = ("cli", "api")


class OntologyRouter(verb.Router):
    slug = "ontology"
    group_description = "The vault's kinds: list, describe, register and change them, and the ingestion constitution."

    def __init__(
        self,
        store: OntologyStore,
        validation: ValidationService,
        constitution_path: Path | None = None,
        write_scope: WriteScope | None = None,
    ) -> None:
        super().__init__()
        self._store = store
        self._validation = validation
        self._constitution_path = constitution_path
        self._write_scope = write_scope or WriteScope()

    @verb.read(name="ontology_list_types", surfaces=_CLI_API)
    @audited("ontology.list")
    async def list_types(self) -> list[TypeSummary]:
        """List the vault's registered kinds, each with the file pattern its entities live under."""
        return [TypeSummary(name=s.name, file_pattern=s.file_pattern, shape=s.shape) for s in self._store.schemas.values()]

    @verb.read(name="ontology_ui", surfaces=_CLI_API)
    @audited("ontology.ui")
    async def ui(self) -> UiModel:
        """Every kind as the owner's web UI draws it: fields and their types, where each link points, the time and summary
        fields, the kinds that may live under it, and the fields of other kinds that link to it (ADR 0082).
        """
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
        parsed = constitution.plugin_rules(self._store.installed_plugins())
        if self._constitution_path is not None:
            parsed = parsed.then(constitution.read(self._constitution_path))
        if parsed.is_empty:
            return None
        parts = [*([parsed.global_body] if parsed.global_body else []), *parsed.scoped_to({f.name for f in schema.fields})]
        return "\n\n".join(parts) or None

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
        async with self._write_scope():
            self._store.upsert(schema)
        return _describe(self._store.get(schema.name), self._store.schemas.values())

    def _guard_meta_schema(self, definition: dict[str, object]) -> None:
        reasons = validate_type_definition(definition)
        if reasons:
            msg = f"malformed_schema: {reasons[0]}"
            raise OntologyInvalidError(
                msg,
                details={"type": definition.get("name"), "check": "malformed_schema", "violations": reasons},
            )

    def _guard_schema_consistency(self, new_schema: EntityType) -> None:
        candidate = {**self._store.schemas, new_schema.name: new_schema}
        refused = {"pattern_cardinality_mismatch", "schema_shape_mismatch"}
        offending = [f for f in schema_findings(candidate) if f.type_ == new_schema.name and f.check in refused]
        if offending:
            first = offending[0]
            msg = f"{first.check}: {first.reason}"
            raise OntologyInvalidError(
                msg,
                details={"type": new_schema.name, "check": first.check},
            )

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
