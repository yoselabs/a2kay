"""Ontology schema models — shared by ontology router, validation, and entity router.

An ``EntityType`` is the canonical in-memory shape of a registered type. The
ontology router persists these to YAML and reloads on startup; validation
consumes them; the entity router uses them to resolve file paths — through
:attr:`EntityType.placement`, which is the half of a type that answers "where"
(:mod:`a2kay.core.vault_placement`).

Schema rules live in one place so drift between persistence, validation, and
write paths is impossible. Per ADR 0012 D8.

**These models ARE the ontology file format.** There is no separate codec: the
wire keys, the field order, which fields are omitted when empty, and which are
injected rather than authored are all declared here, on the model. A hand-written
`_to_yaml`/`_from_yaml` pair used to state the same things a second time, in
another module, in a shape only a reader could check — and the two disagreed (an
unknown key raised `TypeError` on the way in, and a `False` flag was dropped on
the way out under a rule nothing else in the codebase used).
AGENTS.md §2: a model is a codec.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from lean_wire import prune_dict
from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from a2kay.core.field_types import parse as parse_field_type
from a2kay.core.vault_placement import Shape, VaultPlacement, infer_shape

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from a2kay.core.field_types import FieldType


class _Spec(BaseModel):
    """Base for every ontology model: frozen, alias-aware, and empty-pruning.

    - ``frozen`` — a schema is read by the indexer, validation and every write path;
      a mutation from one of them would be invisible to the others.
    - ``populate_by_name`` — a field with a wire alias (``RelationSpec.type_`` ⇒
      ``type``) is still constructible under its Python name in code and tests.
    - ``extra="ignore"`` — a key the vault's YAML carries and this version does not
      understand is dropped, not raised. The meta-schema is the gate that *reports*
      an unrecognized shape; the reader's job is to keep walking (AGENTS.md §2).

    Pruning is spelled per model rather than inherited from `lean_wire.PruneEmpty`,
    because pydantic allows one ``model_serializer`` per class and ``FieldSpec``
    needs its own to drop an inline kind's expansion. `prune_dict` is the shared
    policy either way: ``None``/``""``/``[]``/``{}`` are absent, ``0``/``False`` are
    present values that happen to be falsy.
    """

    model_config = ConfigDict(frozen=True, populate_by_name=True, extra="ignore")


Severity = Literal["warn", "block"]
CheckName = Literal[
    "required_field",
    "body_policy",
    "type_coerce",
    "broken_ref",
    "required_relation",
    "schema_drift",
    "frontmatter_parse",
    "id_written_twice",
    "unplaced_file",
    "relation_as_field",
    "type_mismatch",
    "schema_shape_mismatch",
    "duplicate_position",
    "link_format",
    "link_target",
    "not_an_option",
    "undeclared_field",
]

#: Frontmatter keys the server writes and owns, so no kind declares them. Exempt from
#: ``undeclared_field`` until they move under ``meta`` (entity-is-fields-and-meta).
SERVER_OWNED_KEYS: frozenset[str] = frozenset(
    {"type", "id", "created", "updated", "parent", "attachments", "projection", "projection_status"}
)

#: What a type's markdown body is FOR. a2kay's rows are markdown files —
#: frontmatter is the typed row, the body a text column — and until a type says
#: what that column means for it, nothing can be checked and no template can be
#: held to it. ``derived`` is resolved from ``projection``, never declared: see
#: :attr:`EntityType.body_policy`.
BodyPolicy = Literal["optional", "expected", "none", "derived"]


class FieldSpec(_Spec):
    """Declared frontmatter field on a type.

    ``type`` and ``required`` are written even at their defaults: a field
    declaration a human reads should say what it accepts without the reader
    having to know what this module's defaults are.

    ``type`` is kept as authored; what it means (a link, an inline kind, an ordered
    enum) is read through the properties below, parsed by :mod:`a2kay.core.field_types`.
    """

    name: str
    type: str = "string"  # see a2kay.core.field_types for the grammar
    required: bool = False
    # Optional value constraint (Change 2): allowed values, compiled to a JSON
    # Schema ``enum``. Absent (``None``) means unconstrained by value.
    enum: tuple[str, ...] | None = None
    # A value constraint read from the entity itself: the name of a ``list[string]``
    # field of the same kind whose values this one must be among (an ask's ``answer``
    # is one of its ``options``). An empty or absent list leaves the value free.
    one_of: str | None = None
    # What the graph records for an entity that leaves the field out (ADR 0038). Never
    # written into the entity's file.
    default: str | int | bool | None = None
    # Nested sub-fields: authored for ``object`` / ``list[object]``; for
    # ``list[<inline kind>]`` filled in memory from the inline kind when the ontology
    # loads, and never written back. ``None`` for every flat type.
    fields: tuple[FieldSpec, ...] | None = None
    # The inline kind's ``key`` (ADR 0038): the item field that titles each item and,
    # without an ``id``, gives it its identity. In memory only, set with ``fields``.
    item_key: str | None = Field(default=None, exclude=True)
    # Inherited from the core ``base`` definition rather than declared by the kind. In
    # memory only: the kind's file never carries it.
    inherited: bool = Field(default=False, exclude=True)

    @property
    def _parsed(self) -> FieldType | None:
        return parse_field_type(self.type)

    @property
    def is_list(self) -> bool:
        parsed = self._parsed
        return parsed is not None and parsed.is_list

    @property
    def link_target(self) -> str | None:
        """The kinds a link field points at as written (``company|person``, ``any``), else ``None``."""
        parsed = self._parsed
        return parsed.link_target if parsed is not None else None

    @property
    def link_kinds(self) -> frozenset[str] | None:
        """The kinds a link may reach; ``None`` for ``any`` and for a field that is not a link."""
        target = self.link_target
        if target is None or target == "any":
            return None
        return frozenset(target.split("|"))

    @property
    def node_kind(self) -> str | None:
        """The inline kind each item of a ``list[<inline kind>]`` field is, else ``None``."""
        parsed = self._parsed
        return parsed.node_kind if parsed is not None else None

    @property
    def enum_order(self) -> tuple[str, ...] | None:
        """An ordered enum's values, weakest first, else ``None``."""
        parsed = self._parsed
        return parsed.enum_order if parsed is not None else None

    @property
    def allowed_values(self) -> tuple[str, ...] | None:
        """The values the field accepts, from ``enum[a < b]`` or ``enum:``; ``None`` if any."""
        return self.enum_order or self.enum

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        dumped: dict[str, Any] = handler(self)
        if self.node_kind is not None:
            dumped.pop("fields", None)  # the inline kind's, filled in at load
        kept = prune_dict(dumped)
        kept["type"], kept["required"] = dumped["type"], dumped["required"]
        return kept


# Composition value: (min, max, relation_name). ``max`` is ``None`` when unbounded.
ChildCardinality = tuple[int, "int | None", str]

_CARDINALITY: dict[str, tuple[int, int | None]] = {
    "1": (1, 1),
    "0..1": (0, 1),
    "0..n": (0, None),
    "1..n": (1, None),
}

# The cardinality vocabulary (the meta-schema validates relation tokens against this).
CARDINALITY_TOKENS: frozenset[str] = frozenset(_CARDINALITY)


def parse_cardinality(token: str) -> tuple[int, int | None]:
    """Map a cardinality token to ``(min, max)``; ``max=None`` means unbounded.

    Unknown tokens fall back to ``(0, None)`` (the permissive default), matching
    ``RelationSpec``'s own default of ``"0..n"``.
    """
    return _CARDINALITY.get(token, (0, None))


def format_cardinality(minimum: int, maximum: int | None) -> str:
    """Inverse of :func:`parse_cardinality`: ``(min, max)`` → a display token."""
    if (minimum, maximum) == (1, 1):
        return "1"
    return f"{minimum}..{'n' if maximum is None else maximum}"


class RelationSpec(_Spec):
    """A named relation between this type and another.

    The wire key for the target type is ``type``, not ``type_``: the persisted
    ontology is Open Knowledge Format, and an external OKF tool reads that key
    directly. ``type_`` is only the Python spelling, because ``type`` is a builtin.
    """

    name: str
    # ``None`` means "any type" — the wildcard, omitted from the file entirely.
    type_: str | None = Field(default=None, alias="type")
    cardinality: str = "0..n"  # "1", "0..1", "0..n", "1..n"

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        dumped: dict[str, Any] = handler(self)
        kept = prune_dict(dumped)
        kept["cardinality"] = dumped["cardinality"]
        return kept


class ProjectionSpec(_Spec):
    """A type's declared projection (attachment-projection D-1).

    Declaring a ``projection`` means entities of this type derive their body from a
    raw source attachment via the opinionated converter. The spec is minimal — it
    names only the attachment *role* that feeds the body (default ``source``) —
    because the converter itself is chosen by the attachment's format at dispatch
    time, not declared per kind. Presence of the spec, not its contents, is the
    opt-in signal.
    """

    source_role: str = "source"


class EntityType(_Spec):
    """Full in-memory shape of an ontology type — and the shape of its ``.yml`` file.

    Declaration order IS the file's key order, so the fields below are ordered for a
    human opening the file: identity, then shape, then what it may contain, then the
    smaller declarations.
    """

    name: str
    file_pattern: str
    template: str | None = None
    # Declared file shape (shape-and-convert, D-1). ``None`` means "infer from
    # ``file_pattern``" — legacy ontologies predating this property still load.
    shape: Shape | None = None
    # Optional projection declaration (attachment-projection D-1). ``None`` means
    # the type is non-projecting (behaves exactly as before). Mirrors the optional
    # ``shape``: presence is the opt-in.
    projection: ProjectionSpec | None = None
    #: What this type's body is for — see :data:`BodyPolicy`. ``derived`` is not
    #: settable here; a type with a ``projection`` already has a machine-written
    #: body, so declaring both is refused rather than left to disagree. Read the
    #: effective value from :attr:`body_policy`, never from this field.
    body: BodyPolicy | None = None
    fields: tuple[FieldSpec, ...] = ()
    # What this kind contains: child kind → cardinality token (strict-kind-fields). A
    # child is a file in this entity's folder (one-way-to-store-children).
    children: dict[str, str] = Field(default_factory=dict)
    # The old spelling of composition and links, replaced by `children` and link fields.
    # Still read, so a vault's own older definitions keep working; reported on load.
    required_relations: tuple[RelationSpec, ...] = ()
    allowed_relations: tuple[RelationSpec, ...] = ()
    on_create_emit: tuple[str, ...] = ()
    cardinality_per_instance: int | None = None
    validation_overrides: dict[CheckName, Severity] = Field(default_factory=dict)
    # One-line trigger describing when an agent should reach for this type
    # (lean-ontology D-4). The meta-schema requires it non-empty on every type;
    # its sole consumer is the discovery ``intro`` verb (type menu). Defaults to
    # ``""`` so programmatic construction does not break; a registered/loaded type
    # must declare it.
    when_to_use: str = ""

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """The file: empties dropped (see :class:`_Spec`), inherited fields left to ``base``."""
        dumped: dict[str, Any] = handler(self)
        if isinstance(dumped.get("fields"), list):
            dumped["fields"] = [d for d, f in zip(dumped["fields"], self.fields, strict=True) if not f.inherited]
        written: dict[str, Any] = prune_dict(dumped)
        return written

    @model_validator(mode="after")
    def _body_and_projection_cannot_disagree(self) -> EntityType:
        """A projected body is already machine-written; saying so twice invites drift."""
        if self.projection is not None and self.body is not None:
            msg = f"{self.name}: a type with a projection already derives its body — remove `body: {self.body}`"
            raise ValueError(msg)
        return self

    @property
    def body_policy(self) -> BodyPolicy:
        """What this type's body is for, resolved.

        ``derived`` is read off ``projection`` rather than declared, so the two can
        never disagree — the constructor refuses a type that declares both. An
        undeclared, unprojected type is ``optional``: it asserts nothing, which is
        what every ontology written before this policy existed meant.
        """
        if self.projection is not None:
            return "derived"
        return self.body or "optional"

    def effective_shape(self) -> Shape:
        """The type's shape: the declared ``shape`` if set, else inferred from
        ``file_pattern`` (D-1). The shape-consistency check reads shape through this
        accessor so declaration and inference never diverge.
        """
        return self.shape if self.shape is not None else infer_shape(self.file_pattern)

    @property
    def placement(self) -> VaultPlacement:
        """Where this type's entities live — see :class:`VaultPlacement`.

        Derived from the authored ``file_pattern`` and ``shape``, not a second copy of
        them: the ontology file stays exactly as it was, and everything that used to
        pair ``schema.file_pattern`` with ``core.file_pattern`` by hand asks this
        instead.
        """
        return VaultPlacement(pattern=self.file_pattern, shape=self.effective_shape())

    def relation_names(self) -> dict[str, RelationSpec]:
        """Declared relations of this kind, keyed by ``RelationSpec.name`` (generic-edge-extraction).

        Merged from ``allowed_relations`` + ``required_relations`` — the source the
        indexer consults to decide whether a frontmatter field name is a declared
        relation (and, if so, what edge_type to emit). Unlike :meth:`composition`,
        wildcard relations (``type_=None``) are kept: a wildcard still has a name a
        field can match, it just names no specific child type. When a name appears
        in both, the required (more specific) entry wins, mirroring ``composition``.
        """
        out: dict[str, RelationSpec] = {kind: RelationSpec(name=kind, type_=kind, cardinality=card) for kind, card in self.children.items()}
        for rel in (*self.allowed_relations, *self.required_relations):
            out[rel.name] = rel
        return out

    def child_relations(self, schemas: Mapping[str, Any]) -> dict[str, RelationSpec]:
        """Declared relations whose target kind is placed inside this entity's folder.

        A child is stored one way: as a file in the parent's folder, found by
        ``contained_in`` (ADR 0027). Every other declared relation is a link relation,
        written as a frontmatter link (``person → profile``). ``schemas`` holds the
        target kinds; a relation naming no kind, or an unknown one, is not a child.
        """
        out: dict[str, RelationSpec] = {}
        for name, rel in self.relation_names().items():
            target = schemas.get(rel.type_) if rel.type_ else None
            if "{parent_path}" in str(getattr(target, "file_pattern", "")):
                out[name] = rel
        return out

    def composition(self) -> dict[str, ChildCardinality]:
        """Canonical parent→child structure: ``{child_type: (min, max, relation_name)}``.

        Derived from ``children`` (and the older ``required_relations`` + ``allowed_relations``) (ADR 0027,
        design D-1). This is the single source read by foldering, referential
        validation, auto-emit, and ``intro``. Relations with no ``type_`` (the
        "any type" wildcard) are not composition — they name no child type — and
        are skipped. When a child type appears in both required and allowed
        relations, the required (more specific) entry wins.
        """
        out: dict[str, ChildCardinality] = {}
        for kind, card in self.children.items():
            mn, mx = parse_cardinality(card)
            out[kind] = (mn, mx, kind)
        for rel in (*self.allowed_relations, *self.required_relations):
            if rel.type_ is None:
                continue
            mn, mx = parse_cardinality(rel.cardinality)
            out[rel.type_] = (mn, mx, rel.name)
        return out


class InlineKind(_Spec):
    """A kind stored inside its owner's frontmatter, never in a file of its own (ADR 0038).

    A field of another kind declares ``type: list[<name>]``; each item of that field is
    one of these, indexed as a node owned by the entity. ``key`` names the item field
    that titles each item and, when the item has no ``id``, gives it its identity.
    """

    name: str
    storage: Literal["inline"] = "inline"
    key: str
    when_to_use: str = ""
    fields: tuple[FieldSpec, ...] = ()

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        written: dict[str, Any] = prune_dict(handler(self))
        return written


def expand_inline_fields(schema: EntityType, inline_kinds: Mapping[str, InlineKind]) -> tuple[EntityType, list[str]]:
    """Give each ``list[<inline kind>]`` field its inline kind's fields and key.

    Returns the expanded schema and the names of inline kinds it refers to that are not
    defined. The expansion is in memory only: :class:`FieldSpec` drops it when written.
    """
    missing: list[str] = []
    fields: list[FieldSpec] = []
    for f in schema.fields:
        kind = f.node_kind
        if kind is None:
            fields.append(f)
            continue
        inline = inline_kinds.get(kind)
        if inline is None:
            missing.append(kind)
            fields.append(f)
            continue
        fields.append(f.model_copy(update={"fields": inline.fields, "item_key": inline.key}))
    return schema.model_copy(update={"fields": tuple(fields)}), missing


def inherit_fields(schema: EntityType, base: Iterable[FieldSpec]) -> EntityType:
    """``schema`` with every ``base`` field it does not declare itself, marked inherited."""
    own = {f.name for f in schema.fields}
    inherited = tuple(f.model_copy(update={"inherited": True}) for f in base if f.name not in own)
    return schema.model_copy(update={"fields": (*schema.fields, *inherited)}) if inherited else schema


def valid_parents(child_type: str, schemas: Iterable[EntityType]) -> list[str]:
    """Types whose composition includes ``child_type`` (design D-2).

    A child's parents are derived from composition, never declared child-side,
    so ``adr``'s parents (``project``, ``research``) come from those types
    listing ``adr`` in their relations. Returns type names sorted for stability.
    """
    return sorted(s.name for s in schemas if child_type in s.composition())
