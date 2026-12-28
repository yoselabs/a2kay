"""``EntityType``, the in-memory shape of a registered kind and of its file, with the specs it is built from; inline kinds and aspects."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Literal, cast

from lean_wire import is_empty, prune_dict
from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from a2kay.core.sensitivity import Level
from a2kay.core.vault_placement import Shape, VaultPlacement

if TYPE_CHECKING:
    from collections.abc import Mapping


from a2kay.core.schema.base import BodyPolicy, CheckName, Severity, Spec
from a2kay.core.schema.field import FieldSpec
from a2kay.core.schema.rules import ANCHOR_HINT, PROVENANCE_FIELDS, AnyOf, AtMostOne, Condition, ExactlyOne
from a2kay.core.schema.ui import UiHints

#: How an id looks and is minted (ADR 0050): ``number`` is the highest of the kind plus one,
#: ``slug`` the title's words made unique, ``date`` a ``YYYY-MM-DD`` and ``instant`` a
#: ``YYYY-MM-DD_HH-MM-SSZ`` (the caller's, or taken from the kind's ``time`` field), ``given``
#: whatever the caller names (``profile/me``).
IdType = Literal["number", "slug", "date", "instant", "given"]


_HANDLE_SLOT = re.compile(r"\{n(?::(\d+))?\}")


class IdSpec(Spec, BaseModel):
    """What a kind's id is (ADR 0050). Authored on every kind, never defaulted.

    An id is unique per kind in the vault, and it is the identity: a ref is ``type/id``.
    """

    type: IdType


class NoveltySpec(Spec, BaseModel):
    """How a create of this kind looks for what the vault already holds (ADR 0055).

    ``speaker`` names the link field saying who said or measured it. A create returns the entities of
    the kind that share a speaker, an ``about`` target or the parent, ranked by title (``candidates``),
    and a ``near_duplicate`` warning for one with the same speaker and a near-identical title. The write
    always lands: the server never merges and never refuses on similarity. ``seen`` names the datetime
    field a repetition by the same speaker moves (the agent updates the earlier entity instead).
    """

    speaker: str
    seen: str | None = None


class RouteSpec(Spec, BaseModel):
    """A call the kind's owner vouches for (ADR 0068): the question it answers, the verb and its arguments.

    Data, not a call string, so each surface spells it as it runs it (``find(type="project", …)`` over MCP,
    ``a2kay find --type project …`` at a terminal; see :mod:`a2kay.core.vault.routes`). The loader checks the kinds,
    fields and lifecycle classes it names exist; a contract test runs every one.
    """

    ask: str
    verb: str
    args: dict[str, object] = Field(default_factory=dict)


class HandleSpec(Spec, BaseModel):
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
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = handler(self)
        return written


#: The recorder's machine labels: a diarized track (``S0``, ``S1``; ``P17`` from transcript v4) or the aggregate ``others``.
#: They stay as they are until voice fingerprinting exists, so an unmatched one is not a finding (owner, 2026-11-12).
_MACHINE_LABEL = re.compile(r"[SP]\d+|others", re.IGNORECASE)


def is_machine_label(label: str) -> bool:
    """Whether ``label`` is a recorder's machine label, which names no one and needs no person."""
    return _MACHINE_LABEL.fullmatch(label.strip()) is not None


class EntityType(Spec, BaseModel):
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
    #: The id of the body section that holds action items in the grammar of :mod:`a2kay.core.calls.action_items`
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

    def unmatched_speakers(self, values: Mapping[str, object]) -> dict[str, list[str]]:
        """Unattributed labels by field: the same rule for advice and the computed query field."""
        out: dict[str, list[str]] = {}
        for spec in self.speaker_fields:
            items = values.get(spec.name)
            if not isinstance(items, list):
                continue
            rows = [cast("Mapping[str, object]", i) for i in cast("list[object]", items) if isinstance(i, dict)]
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
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        """The file: empties dropped (see :class:`Spec`), inherited fields left to ``base``."""
        dumped: dict[str, object] = handler(self)
        held = dumped.get("fields")
        if isinstance(held, list):
            listed: list[object] = held
            dumped["fields"] = [d for d, f in zip(listed, self.fields, strict=True) if not (f.inherited or f.aspects)]
        written: dict[str, object] = prune_dict(dumped)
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

    def body_may_be_empty(self, values: Mapping[str, object]) -> bool:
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
        pair ``schema.file_pattern`` with ``core.files.file_pattern`` by hand asks this
        instead.
        """
        return VaultPlacement(pattern=self.file_pattern, shape=self.shape, root=self.root_pattern)


class InlineKind(Spec, BaseModel):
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
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = prune_dict(handler(self))
        return written


class Aspect(Spec, BaseModel):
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
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        written: dict[str, object] = prune_dict(handler(self))
        return written
