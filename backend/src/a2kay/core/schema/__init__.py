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
