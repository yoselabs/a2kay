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

The package is the API: ``base`` holds the vocabularies, ``rules``, ``ui``, ``field`` and ``kind`` the models,
``queries`` the questions asked over a set of kinds.
"""

from __future__ import annotations

from a2kay.core.schema.base import BodyPolicy, CheckName, Severity
from a2kay.core.schema.field import FieldSpec
from a2kay.core.schema.kind import Aspect, EntityType, HandleSpec, IdSpec, IdType, InlineKind, NoveltySpec, RouteSpec, is_machine_label
from a2kay.core.schema.queries import (
    FieldClash,
    children_of,
    effective_fields,
    expand_inline_fields,
    field_type_clashes,
    inherit_fields,
    require_type,
)
from a2kay.core.schema.rules import (
    ANCHOR_HINT,
    PROVENANCE_FIELDS,
    UNKNOWN_THREAD,
    WARN_MISSING,
    AnyOf,
    AtMostOne,
    Condition,
    ExactlyOne,
    is_unknown_thread,
)
from a2kay.core.schema.ui import FieldUi, QueueSpec, UiHints, UiOptions

__all__ = [
    "ANCHOR_HINT",
    "PROVENANCE_FIELDS",
    "UNKNOWN_THREAD",
    "WARN_MISSING",
    "AnyOf",
    "Aspect",
    "AtMostOne",
    "BodyPolicy",
    "CheckName",
    "Condition",
    "EntityType",
    "ExactlyOne",
    "FieldClash",
    "FieldSpec",
    "FieldUi",
    "HandleSpec",
    "IdSpec",
    "IdType",
    "InlineKind",
    "NoveltySpec",
    "QueueSpec",
    "RouteSpec",
    "Severity",
    "UiHints",
    "UiOptions",
    "children_of",
    "effective_fields",
    "expand_inline_fields",
    "field_type_clashes",
    "inherit_fields",
    "is_machine_label",
    "is_unknown_thread",
    "require_type",
]
