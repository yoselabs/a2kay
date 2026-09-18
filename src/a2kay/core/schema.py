"""Ontology schema models — shared by ontology router, validation, and entity router.

An ``EntityType`` is the canonical in-memory shape of a registered type. The
ontology router persists these to YAML and reloads on startup; validation
consumes them; the entity router uses them to resolve file paths.

Schema rules live in one place so drift between persistence, validation, and
write paths is impossible. Per ADR 0012 D8.

**These models ARE the ontology file format.** There is no separate codec: the
wire keys, the field order, which fields are omitted when empty, and which are
injected rather than authored are all declared here, on the model. A hand-written
`_to_yaml`/`_from_yaml` pair used to state the same things a second time, in
another module, in a shape only a reader could check — and the two disagreed (an
unknown key raised `TypeError` on the way in, and `supports_statements: False`
was dropped on the way out under a rule nothing else in the codebase used).
AGENTS.md §2: a model is a codec.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Literal

from lean_wire import prune_dict
from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

if TYPE_CHECKING:
    from collections.abc import Iterable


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
    because pydantic allows one ``model_serializer`` per class and ``EntityType``
    needs its own for the injected ``statements`` field. `prune_dict` is the shared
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
    "id_mismatch",
    "type_mismatch",
    "schema_shape_mismatch",
]

#: What a type's markdown body is FOR. a2kay's rows are markdown files —
#: frontmatter is the typed row, the body a text column — and until a type says
#: what that column means for it, nothing can be checked and no template can be
#: held to it. ``derived`` is resolved from ``projection``, never declared: see
#: :attr:`EntityType.body_policy`.
BodyPolicy = Literal["optional", "expected", "none", "derived"]

# A type's file shape (D7 / shape-and-convert): a ``leaf`` is a flat file whose
# basename carries the node id/slug; a ``container`` is a per-node folder holding
# a ``README.md`` plus any children.
Shape = Literal["leaf", "container"]

# This node's OWN identity placeholders: ``{id}`` or ``{slug}``. ``{parent_path}``
# is the *parent's* path (never this node's identity) and ``{n}`` is an ordinal
# counter, so neither marks a node's own folder.
_OWN_ID_RE = re.compile(r"\{(?:id|slug)(?:[:!][^}]*)?\}")


def infer_shape(file_pattern: str) -> Shape:
    """Infer a type's shape from its ``file_pattern`` (D-1).

    A node is a ``container`` iff it **owns its own folder** — i.e. one of its own
    identity placeholders (``{id}`` or ``{slug}``) appears in a *directory* segment
    of the pattern (``Projects/{id}-{slug}/README.md``, ``People/{id}-{slug}/README.md``).
    Otherwise it is a ``leaf`` — a flat file, whether its id/slug lives in the
    basename (``Notes/{slug}.md``, ``…/decisions/{n:04}-{slug}.md``) or it is a
    parent-nested singleton with no own placeholder at all (``{parent_path}/timeline.md``,
    ``Profile/me.md``). ``{parent_path}`` never makes a container: it is the
    parent's path, not this node's identity.
    """
    directory_segments = file_pattern.split("/")[:-1]
    owns_folder = any(_OWN_ID_RE.search(seg) for seg in directory_segments)
    return "container" if owns_folder else "leaf"


class FieldSpec(_Spec):
    """Declared frontmatter field on a type.

    ``type`` and ``required`` are written even at their defaults: a field
    declaration a human reads should say what it accepts without the reader
    having to know what this module's defaults are.
    """

    name: str
    type: str = "string"  # "string" | "int" | "list[string]" | "bool" | "datetime" | "object" | "list[object]"
    required: bool = False
    # Optional value constraint (Change 2): allowed values, compiled to a JSON
    # Schema ``enum``. Absent (``None``) means unconstrained by value.
    enum: tuple[str, ...] | None = None
    # Nested sub-fields (nested-field-validation): present only for ``object`` /
    # ``list[object]`` types, holding the object's child FieldSpecs (recursively).
    # ``None`` for every flat type — a flat field is byte-identical to before.
    fields: tuple[FieldSpec, ...] | None = None

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        dumped: dict[str, Any] = handler(self)
        kept = prune_dict(dumped)
        kept["type"], kept["required"] = dumped["type"], dumped["required"]
        return kept


# The single canonical ``statements`` field (statement-primitive). Defined once here;
# kinds opt in with ``supports_statements`` and the ontology store injects it. The
# nested shape lives ONLY in this constant so it evolves in one place (step 4 edits it).
STATEMENTS_FIELD: FieldSpec = FieldSpec(
    name="statements",
    type="list[object]",
    required=False,
    fields=(
        FieldSpec(name="content", type="string", required=True),
        FieldSpec(name="link", type="string"),
        FieldSpec(name="evidence", type="list[string]"),
        FieldSpec(name="attributed_to", type="string"),
    ),
)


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
    # Opt-in to the canonical ``statements`` field (statement-primitive). When true,
    # the ontology store injects ``STATEMENTS_FIELD`` into ``fields`` at load/register;
    # the yml carries only this flag, never the nested block.
    supports_statements: bool = False
    # Optional default evidence strength for entities of this kind
    # (evidence-strength-and-basis D6): a known tier (``corroborated``/``documented``)
    # assigned when an entity authors no ``strength`` of its own. ``None`` means the
    # kind supplies no default. Only ``artifact`` declares one today.
    default_strength: str | None = None

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """The file: empties dropped, and the injected ``statements`` field left out.

        ``statements`` is materialized in memory from ``supports_statements`` by
        :func:`apply_conventions`, so writing it back would persist a block nobody
        authored and make the nested shape editable in a vault instead of in code.
        The flag persists; the field it implies does not.
        """
        dumped: dict[str, Any] = handler(self)
        if self.supports_statements:
            dumped["fields"] = [f for f in dumped.get("fields") or () if f.get("name") != "statements"]
        written = prune_dict(dumped)
        # `prune_dict` answers "is this empty", and `False` is not empty — it is a
        # value that happens to be falsy, which is exactly the distinction lean-wire
        # exists to keep. The question here is a different one: is this flag at its
        # default? An opt-in nobody opted into says nothing, and writing it into every
        # type's file would be a line per file that only restates this module.
        if not self.supports_statements:
            written.pop("supports_statements", None)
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

    def relation_names(self) -> dict[str, RelationSpec]:
        """Declared relations of this kind, keyed by ``RelationSpec.name`` (generic-edge-extraction).

        Merged from ``allowed_relations`` + ``required_relations`` — the source the
        indexer consults to decide whether a frontmatter field name is a declared
        relation (and, if so, what edge_type to emit). Unlike :meth:`composition`,
        wildcard relations (``type_=None``) are kept: a wildcard still has a name a
        field can match, it just names no specific child type. When a name appears
        in both, the required (more specific) entry wins, mirroring ``composition``.
        """
        out: dict[str, RelationSpec] = {}
        for rel in (*self.allowed_relations, *self.required_relations):
            out[rel.name] = rel
        return out

    def composition(self) -> dict[str, ChildCardinality]:
        """Canonical parent→child structure: ``{child_type: (min, max, relation_name)}``.

        Derived from ``required_relations`` + ``allowed_relations`` (ADR 0027,
        design D-1). This is the single source read by foldering, referential
        validation, auto-emit, and ``intro``. Relations with no ``type_`` (the
        "any type" wildcard) are not composition — they name no child type — and
        are skipped. When a child type appears in both required and allowed
        relations, the required (more specific) entry wins.
        """
        out: dict[str, ChildCardinality] = {}
        for rel in (*self.allowed_relations, *self.required_relations):
            if rel.type_ is None:
                continue
            mn, mx = parse_cardinality(rel.cardinality)
            out[rel.type_] = (mn, mx, rel.name)
        return out


def apply_conventions(schema: EntityType) -> EntityType:
    """Inject convention fields a kind opts into (statement-primitive).

    When ``supports_statements`` is set, append the canonical ``STATEMENTS_FIELD``
    unless the kind already declares a ``statements`` field (then the authored one
    wins — no double injection). Frozen-safe: returns a new EntityType, never mutates.
    Idempotent — the presence guard makes a second call a no-op. Called by the ontology
    codec so both load and register/update materialize the same effective schema.
    """
    if not schema.supports_statements or any(f.name == "statements" for f in schema.fields):
        return schema
    return schema.model_copy(update={"fields": (*schema.fields, STATEMENTS_FIELD)})


def valid_parents(child_type: str, schemas: Iterable[EntityType]) -> list[str]:
    """Types whose composition includes ``child_type`` (design D-2).

    A child's parents are derived from composition, never declared child-side,
    so ``adr``'s parents (``project``, ``research``) come from those types
    listing ``adr`` in their relations. Returns type names sorted for stability.
    """
    return sorted(s.name for s in schemas if child_type in s.composition())
