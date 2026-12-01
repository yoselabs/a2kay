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

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, cast

from lean_wire import is_empty, prune_dict
from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from a2kay.core.field_types import parse as parse_field_type
from a2kay.core.field_types import type_family
from a2kay.core.sensitivity import Level
from a2kay.core.typed_errors import UnknownTypeError
from a2kay.core.vault_placement import Shape, VaultPlacement

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from a2kay.core.field_types import FieldType


class _Spec(BaseModel):
    """Base for every ontology model: frozen, alias-aware, and empty-pruning.

    - ``frozen`` — a schema is read by the indexer, validation and every write path;
      a mutation from one of them would be invisible to the others.
    - ``extra="ignore"`` — a key the vault's YAML carries and this version does not
      understand is dropped, not raised. The meta-schema is the gate that *reports*
      an unrecognized shape; the reader's job is to keep walking (AGENTS.md §2).

    Pruning is spelled per model rather than inherited from `lean_wire.PruneEmpty`,
    because pydantic allows one ``model_serializer`` per class and ``FieldSpec``
    needs its own to drop an inline kind's expansion. `prune_dict` is the shared
    policy either way: ``None``/``""``/``[]``/``{}`` are absent, ``0``/``False`` are
    present values that happen to be falsy.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")


Severity = Literal["info", "warn", "block"]
CheckName = Literal[
    "required_field",
    "body_policy",
    "type_coerce",
    "broken_ref",
    "schema_drift",
    "frontmatter_parse",
    "id_written_twice",
    "unplaced_file",
    "relation_as_field",
    "type_mismatch",
    "schema_shape_mismatch",
    "link_format",
    "link_target",
    "not_an_option",
    "duplicate_member",
    "undeclared_field",
    "invalid_status",
    "invalid_value",
    "missing_section",
    # What a verb write sends that does not fit its field (write-values-fit-their-field):
    # the write-input check only, never a finding over a whole file.
    "wrong_type",
    "link_not_found",
    # Content rules (content-homes D3, ADR 0052): refused at write, reported by the doctor.
    "title_markup",
    "path_link",
    "link_label_mismatch",
    "duplicate_entity",
    "duplicate_alias",
    "shadowed_name",
    "known_key_in_extra",
    "duplicate_body",
    "invalid_id",
    # A ``string`` field holds more characters than its ``max_length`` (ADR 0091).
    "too_long",
    "plugin_not_installed",
    # A list declares an item field whose name the vault already types otherwise (ADR 0042 item 14).
    "field_type_clash",
    # A `standalone` field leans on its context: a pronoun or a relative date (ADR 0055); see ADR 0072 for what a write refuses.
    "unresolved_deictic",
    # A body holds a backslash before a quote outside code: an escape the writer's encoder meant to eat. Advice.
    # Two entities of a kind that declares `novelty` say one thing: same speaker, near-identical title (ADR 0055).
    "near_duplicate",
    # An entity says honestly that its source is lost (ADR 0062): a count the owner works down. Info.
    "source_lost",
    # A source_lost that names records the source may be (a2kay-6x01.30): a source to pick, listed apart from the lost. Info.
    "source_unpicked",
    # An excerpt's record has text to point at and the entity names no passage of it; a quote the text lacks (ADR 0065). Advice.
    "excerpt_missing",
    "quote_not_found",
    # An observation above `reported` whose only record is a doc under its own research: the claim vouches for itself. Advice.
    "circular_evidence",
    # A page's `stage` is a stage of another project (ADR 0083): refused at write. Its date outside its stage's range is advice.
    "stage_not_of_project",
    "outside_stage_range",
    # A body or a text field names a file on this machine outside the vault: the reader cannot follow it. Advice.
    "local_path_outside_vault",
    # The doctor's structural gap check (a2kay-g0wf.2): a statement that claims more than it shows, one whose cited
    # record changed after it, two live assessments that contradict each other. Info; no model, no refusal.
    "gap_unsupported",
    "gap_stale_evidence",
    "gap_conflict",
    # A statement rests on an assessment that is retired or refuted (a2kay-wkex). Info.
    "gap_cites_done",
    # A field a kind recommends while a condition holds is not there (ADR 0065): advice.
    "thread_missing",
    # The reason the format 7 migration stamped on a judgement that predates provenance fields (ADR 0065): its own count. Info.
    "provenance_predates",
    # Doctor and write findings made outside the content engines, declared so one table sets every tier (ADR 0052).
    "expired",
    "waiting_link",
    "job_kinds_missing",
    "model_budget_exhausted",
    "unbound_link",
    "novelty_unchecked",
    "composition_unknown_type",
    "pattern_cardinality_mismatch",
    # A person named by a first name more than one person answers to, in a field that holds person names (ADR 0076): refused at write.
    "ambiguous_name",
    # A list of who-is-who items (a conversation's speakers) holds a label with no person matched to it (ADR 0076): advice.
    "unmatched_speaker",
    # A call names a project its calendar title, transcript, people and attribution rows never back (a2kay-ba8o.35): advice.
    "project_without_evidence",
]

#: What a type's markdown body is FOR. a2kay's rows are markdown files —
#: frontmatter is the typed row, the body a text column — and until a type says
#: what that column means for it, nothing can be checked. See :attr:`EntityType.body_policy`.
BodyPolicy = Literal["optional", "expected", "none"]


class FieldUi(_Spec):
    """What the owner UI may be told about one field (ADR 0082): a unit the type cannot say. Never a look."""

    format: Literal["duration"] | None = None


class QueueSpec(_Spec):
    """A kind's queue: the entities that wait for the owner (ADR 0082, amended by ADR 0086). Triage lists every declared queue.

    An item waits in one of two ways, and a queue says exactly one. ``status`` names the enum field whose ``classes``
    say what waits, ``waiting`` the class (``live``). Or ``empty`` names a field and the item waits while that field is
    empty (an ask while it has no ``answer``). ``owner`` is the field saying who owes it, ``due`` the datetime field
    saying when; both are optional. That is the whole grammar: one equality or one empty-test on one field.
    """

    status: str | None = None
    waiting: str | None = None
    empty: str | None = None
    owner: str | None = None
    due: str | None = None


class UiOptions(_Spec):
    """The views a kind offers (ADR 0082): the enum a board groups by, how a list is ordered, whether it has a calendar."""

    board: str | None = None
    sort: str | None = None
    calendar: bool | None = None


class UiHints(_Spec):
    """Hints for the owner UI (ADR 0082): the UI decides how a kind looks and what it shows; these say what it cannot know.

    ``order`` puts fields first, ``together`` names fields shown as one block, ``hide`` fields that are noise on a page,
    ``options`` the views offered, ``queue`` makes the kind a source of Triage. The UI may ignore any of them.
    """

    order: tuple[str, ...] = ()
    together: tuple[tuple[str, ...], ...] = ()
    hide: tuple[str, ...] = ()
    options: UiOptions | None = None
    queue: QueueSpec | None = None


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
    # The most characters a ``string`` value may hold (compiled to JSON Schema ``maxLength``); a longer one is
    # refused as ``too_long`` naming the limit. Absent means no limit.
    max_length: int | None = None
    # Lifecycle classes over the enum's values (mcp-wire-v2 D17): class name → values.
    # `find(where={"status": "@open"})` matches a class; `intro`'s map counts `live`.
    classes: dict[str, tuple[str, ...]] | None = None
    # What the graph records for an entity that leaves the field out (ADR 0038). Never
    # written into the entity's file.
    default: str | int | bool | None = None
    # A value a read withholds unless the call may see this level (entity-sensitivity): the
    # entity stays findable, only this field is left out.
    sensitivity: Level | None = None
    # Nested sub-fields: authored for ``object`` / ``list[object]``; for
    # ``list[<inline kind>]`` filled in memory from the inline kind when the ontology
    # loads, and never written back. ``None`` for every flat type.
    fields: tuple[FieldSpec, ...] | None = None
    # What a refusal of a missing required value tells the writer to do (ADR 0055): the teaching half
    # of ``required_field``, written by the kind's author. Never shown in a kind's contract.
    hint: str | None = None
    # The value must read on its own, away from where it was written (ADR 0055): a pronoun or a
    # relative date in it (``they``, ``next week``) earns an ``unresolved_deictic`` finding (ADR 0072).
    standalone: bool | None = None
    # What the owner UI may be told about the field: a unit the type cannot say (ADR 0082).
    ui: FieldUi | None = None
    # The strings are names of persons (a conversation's ``participants``): a first name that more than one person
    # answers to is an ``ambiguous_name`` (ADR 0076), so the writer gives the full name.
    person_names: bool | None = None
    # The field is retired: still read, refused on write, and this says what a writer does instead (ADR 0075).
    retired: str | None = None
    # The inline kind's ``key`` (ADR 0038): the item field that titles each item and,
    # without an ``id``, gives it its identity. In memory only, set with ``fields``.
    item_key: str | None = Field(default=None, exclude=True)
    # Inherited from the core ``base`` definition rather than declared by the kind. In
    # memory only: the kind's file never carries it.
    inherited: bool = Field(default=False, exclude=True)
    # The aspects (``plugin.aspect``) that declare this field of the kind, when it is one a
    # plugin's aspect adds (ADR 0042 item 11). In memory only: the kind's file never carries it.
    aspects: tuple[str, ...] = Field(default=(), exclude=True)

    @property
    def _parsed(self) -> FieldType | None:
        return parse_field_type(self.type)

    @property
    def is_list(self) -> bool:
        parsed = self._parsed
        return parsed is not None and parsed.is_list

    @property
    def is_set(self) -> bool:
        """Whether the field is a ``set[…]``: changed by ``add``/``remove``, never resent whole."""
        parsed = self._parsed
        return parsed is not None and parsed.is_set

    @property
    def link_target(self) -> str | None:
        """The kinds a link field points at as written (``org|person``, ``any``), else ``None``."""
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


#: How an id looks and is minted (ADR 0050): ``number`` is the highest of the kind plus one,
#: ``slug`` the title's words made unique, ``date`` a ``YYYY-MM-DD`` and ``instant`` a
#: ``YYYY-MM-DD_HH-MM-SSZ`` (the caller's, or taken from the kind's ``time`` field), ``given``
#: whatever the caller names (``profile/me``).
IdType = Literal["number", "slug", "date", "instant", "given"]

_HANDLE_SLOT = re.compile(r"\{n(?::(\d+))?\}")


class IdSpec(_Spec):
    """What a kind's id is (ADR 0050). Authored on every kind, never defaulted.

    An id is unique per kind in the vault, and it is the identity: a ref is ``type/id``.
    """

    type: IdType


class NoveltySpec(_Spec):
    """How a create of this kind looks for what the vault already holds (ADR 0055).

    ``speaker`` names the link field saying who said or measured it. A create returns the entities of
    the kind that share a speaker, an ``about`` target or the parent, ranked by title (``candidates``),
    and a ``near_duplicate`` warning for one with the same speaker and a near-identical title. The write
    always lands: the server never merges and never refuses on similarity. ``seen`` names the datetime
    field a repetition by the same speaker moves (the agent updates the earlier entity instead).
    """

    speaker: str
    seen: str | None = None


class RouteSpec(_Spec):
    """A call the kind's owner vouches for (ADR 0068): the question it answers, the verb and its arguments.

    Data, not a call string, so each surface spells it as it runs it (``find(type="project", …)`` over MCP,
    ``a2kay find --type project …`` at a terminal; see :mod:`a2kay.core.routes`). The loader checks the kinds,
    fields and lifecycle classes it names exist; a contract test runs every one.
    """

    ask: str
    verb: str
    args: dict[str, Any] = Field(default_factory=dict)


class HandleSpec(_Spec):
    """How people number a kind's entities inside their parent (ADR 0050): ``ADR 0007``.

    The number is minted per parent (the highest under that parent plus one), stored as the
    entity's ``handle`` field and shown through ``format``, which holds ``{n}`` or ``{n:04}``.
    It is a name, never an identity: a link stores ``type/id``, and a move to another parent
    mints the entity a new handle.
    """

    format: str
    scope: Literal["parent"]

    @property
    def slot(self) -> re.Match[str] | None:
        return _HANDLE_SLOT.search(self.format)

    def render(self, n: int) -> str:
        """``format`` with ``n`` in its slot, zero-padded to the slot's width."""
        match = self.slot
        if match is None:
            return self.format
        width = int(match[1] or 0)
        return self.format[: match.start()] + str(n).zfill(width) + self.format[match.end() :]

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        written: dict[str, Any] = handler(self)
        return written


#: The reserved value of a conversation's ``thread`` for a source that carries none (ADR 0072): written once, here.
UNKNOWN_THREAD = "unknown"


def is_unknown_thread(value: object) -> bool:
    """Whether ``value`` is the reserved ``unknown`` thread: trimmed, case-insensitive. It names no chat."""
    return isinstance(value, str) and value.strip().casefold() == UNKNOWN_THREAD


#: The fields a condition may ``warn`` about, and the check that says so.
WARN_MISSING: dict[str, CheckName] = {"thread": "thread_missing"}


def _said(expected: str | list[str] | bool) -> str:  # noqa: FBT001
    """A ``when`` value in words: ``a or b``, ``true``."""
    if isinstance(expected, list):
        return " or ".join(expected)
    return str(expected).lower() if isinstance(expected, bool) else expected


class Condition(_Spec):
    """What a kind requires while a field has a value (ontology-v2 D9).

    ``when`` maps a field to the value, or values, that switch the rule on; every pair
    must hold. The rest says what is then required: every field in ``require``, at
    least one in ``require_one_of``, a ``## <require_section>`` heading in the body,
    and none of the values in ``disallow``. A field counts as present when it has
    content (required-means-content).

    ``body: optional`` is the one thing a condition relaxes: a kind whose body is
    ``expected`` may leave it empty while the rule holds (a refused option says all it has
    in ``refused_because``). The meta-schema refuses it on a kind that expects no body.
    """

    when: dict[str, str | bool | list[str]]
    require: tuple[str, ...] = ()
    require_one_of: tuple[str, ...] = ()
    require_section: str | None = None
    disallow: dict[str, list[str]] = Field(default_factory=dict)
    body: Literal["optional"] | None = None
    #: Fields whose absence is advice, not a refusal, while the rule holds: the check is ``<field>_missing``
    #: (:data:`WARN_MISSING` names the fields that have one).
    warn: tuple[str, ...] = ()
    #: How to satisfy the rule, said in the refusal of a ``require`` or ``require_one_of``.
    hint: str | None = None

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """The file: empties dropped (see :class:`_Spec`)."""
        written: dict[str, Any] = prune_dict(handler(self))
        return written

    def holds(self, values: Mapping[str, Any]) -> bool:
        """Whether every ``when`` pair matches ``values``."""
        for field, expected in self.when.items():
            options = expected if isinstance(expected, list) else [expected]
            if values.get(field) not in options:
                return False
        return True

    def describe(self) -> str:
        """The switch, in words: ``status is refuted``."""
        parts = []
        for field, expected in self.when.items():
            shown = _said(expected)
            parts.append(f"{field} is {shown}")
        return " and ".join(parts)

    def state(self) -> str:
        """The state the rule switches on with what it then requires, as a refusal offers it:
        ``status: refused with refused_because and revisit_trigger``."""
        switch = ", ".join(f"{k}: {_said(v)}" for k, v in self.when.items())
        needs = [*self.require, *(["one of " + "/".join(self.require_one_of)] if self.require_one_of else [])]
        return switch + (f" with {' and '.join(needs)}" if needs else "")

    def fields_named(self) -> set[str]:
        """Every field this rule reads or requires."""
        return {*self.when, *self.require, *self.require_one_of, *self.disallow, *self.warn}


class ExactlyOne(_Spec):
    """Exactly one of ``fields`` has content on every entity of the kind (ADR 0062): a source cited, or
    honestly said to be lost. ``hint`` says how to satisfy it, and is in the refusal."""

    fields: tuple[str, ...]
    hint: str = ""

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        written: dict[str, Any] = prune_dict(handler(self))
        return written


class AnyOf(_Spec):
    """At least one of ``fields`` has content on every entity of the kind (ADR 0065): a judgement stands on
    a record, its evidence, or a stated loss. ``hint`` says how to satisfy it, and is in the refusal."""

    fields: tuple[str, ...]
    hint: str = ""

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        written: dict[str, Any] = prune_dict(handler(self))
        return written


class AtMostOne(_Spec):
    """No more than one of ``fields`` has content (ADR 0065): a record cited, or its loss stated, not both."""

    fields: tuple[str, ...]

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        written: dict[str, Any] = prune_dict(handler(self))
        return written


#: The two fields of an anchor set that name where a claim came from: a record, or why none exists.
#: A claim holds at most one of them (ADR 0062, 0065).
PROVENANCE_FIELDS = ("derived_from", "source_lost")

#: The one refusal hint of the anchored rule, for every claim kind that declares ``anchors``.
ANCHOR_HINT = (
    "cite the record it came from in derived_from (a conversation, doc, source, inbox item), or say in source_lost "
    "why none exists; if this does not fit what you file, call feedback naming the rule"
)


#: The recorder's machine labels: a diarized track (``S0``, ``S1``; ``P17`` from transcript v4) or the aggregate ``others``.
#: They stay as they are until voice fingerprinting exists, so an unmatched one is not a finding (owner, 2026-11-12).
_MACHINE_LABEL = re.compile(r"[SP]\d+|others", re.IGNORECASE)


def is_machine_label(label: str) -> bool:
    """Whether ``label`` is a recorder's machine label, which names no one and needs no person."""
    return _MACHINE_LABEL.fullmatch(label.strip()) is not None


class EntityType(_Spec):
    """Full in-memory shape of an ontology type — and the shape of its ``.yml`` file.

    Declaration order IS the file's key order, so the fields below are ordered for a
    human opening the file: identity, then shape, then what it may contain, then the
    smaller declarations.
    """

    name: str
    #: What an id of this kind is (ADR 0050). Every kind says it.
    id: IdSpec
    #: How people number this kind inside its parent (ADR 0050); ``None``: they do not.
    handle: HandleSpec | None = None
    #: Where an entity is stored when it may also sit at the root (ontology-v2 D9): a
    #: create with no parent uses it, one with a parent uses ``file_pattern``.
    root_pattern: str | None = None
    file_pattern: str
    # Declared file shape (shape-and-convert, D-1).
    shape: Shape
    #: What this type's body is for — see :data:`BodyPolicy`. Read the effective value
    #: from :attr:`body_policy`, never from this field.
    body: BodyPolicy | None = None
    fields: tuple[FieldSpec, ...] = ()
    #: The kinds this kind may live under (ADR 0042 item 14). The child names its parents,
    #: so a plugin kind can sit under a kernel kind without editing it. A child is a file in
    #: its parent's folder (one-way-to-store-children); anything else this kind points at is
    #: a link field. What a kind expects inside it is ``guidance`` and ``conditions``, not a list.
    parents: tuple[str, ...] = ()
    on_create_emit: tuple[str, ...] = ()
    #: What is required while a field has a value — see :class:`Condition`.
    conditions: tuple[Condition, ...] = ()
    #: Sets of fields of which exactly one must have content — see :class:`ExactlyOne`.
    exactly_one: tuple[ExactlyOne, ...] = ()
    #: Sets of fields of which at least one must have content — see :class:`AnyOf`.
    any_of: tuple[AnyOf, ...] = ()
    #: Sets of fields of which no more than one may have content — see :class:`AtMostOne`.
    at_most_one: tuple[AtMostOne, ...] = ()
    #: The fields a claim of this kind may stand on (ADR 0062, 0065): at least one has content, and of
    #: ``derived_from`` / ``source_lost`` no more than one. One rule for every claim kind, with one hint
    #: (:data:`ANCHOR_HINT`); read the effective rules from :attr:`any_of_rules` and :attr:`at_most_one_rules`.
    anchors: tuple[str, ...] = ()
    #: Fields no two entities of this kind may share a value of (a source's ``url``); a list of fields is a compound
    #: group, refused only when every member matches (ADR 0090). Read it as :attr:`unique_keys`.
    unique: tuple[str | tuple[str, ...], ...] = ()
    #: The ``datetime`` field(s) holding when it happened — the kind's domain time
    #: (02-time-and-order §5.1). The first non-empty one is the node's ``when``; with none,
    #: ``when`` falls back to ``created``. ``when:`` is taken by conditions, hence the name.
    time: str | tuple[str, ...] | None = None
    #: The level every entity of this kind has at least (entity-sensitivity); an entity's own
    #: ``sensitivity`` may raise it, never lower it.
    sensitivity: Level | None = None
    #: The fields a ``find`` row summarizes an entity by, in order (mcp-wire-v2 D14): at
    #: most four top-level scalar or single-link fields, checked by the meta-schema.
    summary: tuple[str, ...] = ()
    cardinality_per_instance: int | None = None
    validation_overrides: dict[CheckName, Severity] = Field(default_factory=dict)
    #: Whether a create looks for near matches, and by which speaker field (ADR 0055); ``None``: it does not.
    novelty: NoveltySpec | None = None
    #: The id of the body section that holds action items in the grammar of :mod:`a2kay.core.action_items`
    #: (``action-items``); a line there outside the grammar is refused at write (ADR 0075). ``None``: the kind has none.
    action_items: str | None = None
    # One-line trigger describing when an agent should reach for this type
    # (lean-ontology D-4). The meta-schema requires it non-empty on every type;
    # its sole consumer is the discovery ``intro`` verb (type menu). Defaults to
    # ``""`` so programmatic construction does not break; a registered/loaded type
    # must declare it.
    when_to_use: str = ""
    #: How an entity of this kind is usually written — a decision's Y-statement, a
    #: project's sections (kinds-without-templates). Returned by ``ontology.describe``,
    #: never written into an entity.
    guidance: str = ""
    #: The word that files this kind in ``intro``'s first screen (``record``, ``work``); the plugin's
    #: ``groups`` say what each group is. A kind that says none falls in ``other`` — no kind is hidden.
    group: str = ""
    #: The calls that answer this kind's everyday questions (at most 3), shown by ``intro(kinds=[…])``.
    routes: tuple[RouteSpec, ...] = ()
    #: Hints for the owner UI (ADR 0082); ``None``: the UI decides everything.
    ui: UiHints | None = None

    @property
    def speaker_fields(self) -> tuple[FieldSpec, ...]:
        """Inline fields mapping labels to persons (ADR 0076), whatever the kind calls them."""
        return tuple(
            spec
            for spec in self.fields
            if spec.node_kind is not None and any(f.name == "person" and f.link_target == "person" for f in spec.fields or ())
        )

    def unmatched_speakers(self, values: Mapping[str, Any]) -> dict[str, list[str]]:
        """Unattributed labels by field: the same rule for advice and the computed query field."""
        out: dict[str, list[str]] = {}
        for spec in self.speaker_fields:
            items = values.get(spec.name)
            if not isinstance(items, list):
                continue
            rows = [cast("Mapping[str, Any]", i) for i in cast("list[object]", items) if isinstance(i, dict)]
            labels = [
                str(row["label"])
                for row in rows
                if row.get("label") and is_empty(row.get("person")) and not is_machine_label(str(row["label"]))
            ]
            if labels:
                out[spec.name] = labels
        return out

    def companion_kinds(self) -> list[str]:
        """Kinds created alongside a new entity of this kind (depth 1, ADR 0012 / 0027): ``on_create_emit``."""
        return list(self.on_create_emit)

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """The file: empties dropped (see :class:`_Spec`), inherited fields left to ``base``."""
        dumped: dict[str, Any] = handler(self)
        if isinstance(dumped.get("fields"), list):
            dumped["fields"] = [d for d, f in zip(dumped["fields"], self.fields, strict=True) if not (f.inherited or f.aspects)]
        written: dict[str, Any] = prune_dict(dumped)
        return written

    @model_validator(mode="after")
    def _root_pattern_names_no_parent(self) -> EntityType:
        """The root pattern is where an entity goes when it has no parent."""
        if self.root_pattern is not None and "{parent_path}" in self.root_pattern:
            msg = f"{self.name}: root_pattern places an entity with no parent, so it cannot use {{parent_path}}"
            raise ValueError(msg)
        return self

    @property
    def any_of_rules(self) -> tuple[AnyOf, ...]:
        """The ``any_of`` rules in force: the declared ones, then the anchored rule when the kind has anchors."""
        return (*self.any_of, AnyOf(fields=self.anchors, hint=ANCHOR_HINT)) if self.anchors else self.any_of

    @property
    def at_most_one_rules(self) -> tuple[AtMostOne, ...]:
        """The ``at_most_one`` rules in force: the declared ones, then the provenance pair when the kind anchors on both."""
        pair = tuple(name for name in PROVENANCE_FIELDS if name in self.anchors)
        return (*self.at_most_one, AtMostOne(fields=pair)) if len(pair) == len(PROVENANCE_FIELDS) else self.at_most_one

    @property
    def body_policy(self) -> BodyPolicy:
        """What this type's body is for, resolved: an undeclared type is ``optional``, which
        asserts nothing — what every ontology written before this policy existed meant."""
        return self.body or "optional"

    def body_may_be_empty(self, values: Mapping[str, Any]) -> bool:
        """Whether an ``expected`` body may stay empty for an entity holding ``values``: a condition
        declaring ``body: optional`` holds."""
        return any(rule.body == "optional" and rule.holds(values) for rule in self.conditions)

    @property
    def unique_keys(self) -> tuple[tuple[str, ...], ...]:
        """Each ``unique`` entry as a group of fields: a plain field is a group of one."""
        return tuple((u,) if isinstance(u, str) else u for u in self.unique)

    @property
    def unique_labels(self) -> list[str]:
        """Each group named for a reader: ``url``, or ``title + about`` for a compound one."""
        return [" + ".join(group) for group in self.unique_keys]

    @property
    def time_fields(self) -> tuple[str, ...]:
        """The declared domain-time fields, in the order they are tried; empty for none."""
        if self.time is None:
            return ()
        return (self.time,) if isinstance(self.time, str) else self.time

    def handle_label(self, number: object) -> str | None:
        """The handle ``number`` makes as people write it (``ADR 0007``), else ``None`` for a kind with no handle or no number."""
        if self.handle is None or not isinstance(number, int) or isinstance(number, bool):
            return None
        return self.handle.render(number)

    @property
    def placement(self) -> VaultPlacement:
        """Where this type's entities live — see :class:`VaultPlacement`.

        Derived from the authored ``file_pattern`` and ``shape``, not a second copy of
        them: the ontology file stays exactly as it was, and everything that used to
        pair ``schema.file_pattern`` with ``core.file_pattern`` by hand asks this
        instead.
        """
        return VaultPlacement(pattern=self.file_pattern, shape=self.shape, root=self.root_pattern)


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
    #: The datetime field(s) holding when an item happened, as on a file kind: the owner UI's calendar places it by this.
    time: str | tuple[str, ...] | None = None
    #: Hints for the owner UI (ADR 0082), a queue above all: an action item waits for the owner.
    ui: UiHints | None = None

    @property
    def time_fields(self) -> tuple[str, ...]:
        """The declared domain-time fields, in the order they are tried; empty for none."""
        if self.time is None:
            return ()
        return (self.time,) if isinstance(self.time, str) else self.time

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        written: dict[str, Any] = prune_dict(handler(self))
        return written


class Aspect(_Spec):
    """A plugin's fields on another kind's entity, as ``.a2kay/aspects/<plugin>.<aspect>.yml`` declares it.

    ``name`` is the full ``plugin.aspect`` id (``crm.contact``), taken from the file's name; each
    field's name carries the plugin prefix once loaded (``crm.stage``). ``aspect_of`` names the
    kinds it attaches to. Fields only: no body, no statuses of its own (ADR 0042 item 11).
    """

    name: str
    aspect_of: tuple[str, ...] = ()
    guidance: str = ""
    fields: tuple[FieldSpec, ...] = ()

    @property
    def plugin(self) -> str:
        """The plugin that declares it: the prefix of its fields."""
        return self.name.partition(".")[0]

    def attaches_to(self, kind: str) -> bool:
        """Whether it may attach to ``kind``: named in full, or by the bare name of a plugin kind."""
        return any(kind == target or kind.endswith(f".{target}") for target in self.aspect_of)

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
    """``schema`` with every ``base`` field it does not declare itself, marked inherited, and the ``handle`` a handled kind keeps."""
    own = {f.name for f in schema.fields}
    inherited = tuple(f.model_copy(update={"inherited": True}) for f in base if f.name not in own)
    if schema.handle is not None and "handle" not in own:
        inherited = (*inherited, FieldSpec(name="handle", type="int", inherited=True))
    return schema.model_copy(update={"fields": (*schema.fields, *inherited)}) if inherited else schema


def effective_fields(fields: Mapping[str, Any], schema: EntityType | None) -> tuple[dict[str, Any], list[str]]:
    """``fields`` with each declared default the entity left out, and the names it filled.

    The one place a kind default becomes a value (ADR 0038). The graph indexer records
    these as properties and ``entity_read`` shows them, marked: a query that matches
    ``status=new`` and a read that shows the same entity cannot disagree. Absent is
    :func:`lean_wire.is_empty` on both sides — ``0`` and ``False`` are authored values.
    """
    out = dict(fields)
    defaulted: list[str] = []
    for f in schema.fields if schema is not None else ():
        if f.default is not None and is_empty(out.get(f.name)):
            out[f.name] = f.default
            defaulted.append(f.name)
    return out, defaulted


def children_of(parent: str, schemas: Iterable[EntityType]) -> list[str]:
    """The kinds that may live under ``parent``: every kind naming it in its ``parents``, sorted.

    Read off the children's own declarations (ADR 0042 item 14), so a plugin's kind appears
    under a kernel kind the moment the plugin is installed. The single source for foldering,
    referential validation and ``intro``.
    """
    return sorted(s.name for s in schemas if parent in s.parents)


@dataclass(frozen=True)
class FieldClash:
    """A field name two kinds declare as different types: the first kind that did, and the one that disagrees."""

    field: str
    kind: str
    type: str
    other_kind: str
    other_type: str

    def describe(self) -> str:
        """The refusal's sentence: both kinds, both types, and the way out."""
        return (
            f"field_type_clash: '{self.field}' is {self.type} in {self.kind} but {self.other_type} in {self.other_kind}; "
            "a field name has one type across the vault, so rename one of them"
        )


def field_type_clashes(schemas: Iterable[EntityType]) -> list[FieldClash]:
    """Every field name declared with different types by different kinds (ADR 0042 item 14).

    A type is the shape of the value (:func:`~a2kay.core.field_types.type_family`): links to
    different kinds agree, and an enum is the string it constrains. Fields a kind inherits
    from the core ``base`` are the same everywhere and are not compared. One clash per
    disagreeing kind, each against the first kind that declared the name.
    """
    first: dict[str, tuple[str, str]] = {}
    clashes: list[FieldClash] = []
    for schema in sorted(schemas, key=lambda s: s.name):
        for spec in schema.fields:
            if spec.inherited:
                continue
            seen = first.setdefault(spec.name, (schema.name, spec.type))
            if seen[0] != schema.name and type_family(seen[1]) != type_family(spec.type):
                clashes.append(FieldClash(spec.name, seen[0], seen[1], schema.name, spec.type))
    return clashes


def require_type(schemas: dict[str, EntityType], type_: str) -> EntityType:
    """Return the ``EntityType`` for ``type_``, or raise a self-correcting error.

    The single "type not registered" path (surface-hardening F4): when ``type_``
    is absent from ``schemas`` it raises :class:`UnknownTypeError` carrying the
    sorted registered-type set in ``details`` so an agent corrects from the error
    alone, without a second exploratory round-trip. All five former bare
    ``NotFoundError(f"type not registered: …")`` sites converge here.
    """
    schema = schemas.get(type_)
    if schema is None:
        # A plugin kind is `plugin.kind`; the bare name finds it when only one plugin has it.
        named = sorted(name for name in schemas if name.endswith(f".{type_}"))
        if len(named) == 1:
            return schemas[named[0]]
        if named:
            msg = f"ambiguous_type: {type_} is {', '.join(named)}; use the full name"
            raise UnknownTypeError(msg, details={"type": type_, "candidates": named, "registered": sorted(schemas)})
        msg = f"unknown_type: {type_}"
        raise UnknownTypeError(
            msg,
            details={"type": type_, "registered": sorted(schemas)},
        )
    return schema
