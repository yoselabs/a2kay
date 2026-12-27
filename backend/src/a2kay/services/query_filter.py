"""A query's ``where`` and ``order``, checked against the ontology and typed for the store.

The read side of the closed world (04-loud-closed-world): the ontology knows every kind,
every field of a kind, every enum value and every field's type, so a filter that names
something it rules out is refused with the valid set — never answered with an empty page
that reads as "no data". Silence is left for one case only: a free value nobody holds.

The same declarations type the comparison (02-time-and-order): a ``datetime`` field
compares as a span, so ``{"date": "2026-07"}`` is July and ``{"date>=": "2026-07-01"}`` a
range; an ``int`` field and an ordered enum (by rank) compare as numbers; anything else is
text, where only ``=`` and ``!=`` mean something; a link field names an entity (a ref or a
name) and matches the edge to it. The store receives
:class:`~a2kay.services.graph.store.Predicate` and :class:`~a2kay.services.graph.store.Sort`
values and stays ontology-free.

``where`` keys carry their operator as a suffix — ``field``, ``field!=``, ``field>=``,
``field>``, ``field<=``, ``field<`` — so the wire schema stays ``dict[str, str]``. A value
``@<class>`` on an enum field that declares lifecycle classes matches the class's values
(mcp-wire-v2 D17). ``path`` is storage, not a field: no filter or order names it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time
from typing import TYPE_CHECKING, cast

from a2effect import AppError
from partial_time import interval

from a2kay.core.meta_schema import VIRTUAL_TIME_FIELD
from a2kay.core.schema import FieldSpec, require_type
from a2kay.core.schema.field_schema import TIME_FORMS
from a2kay.core.sensitivity import rank
from a2kay.core.typed_errors import BadOrderError, InvalidFilterError
from a2kay.services.addressing import ref_of
from a2kay.services.graph.store import Operator, Predicate, Sort, ValueKind
from a2kay.services.graph.store_schema import ATTACHMENT_SHA, NODE_FIELD_COLUMNS

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.schema import EntityType, RouteSpec

_KEY = re.compile(r"^(?P<field>[A-Za-z_][A-Za-z0-9_.]*?)(?P<op>>=|<=|!=|>|<)?$")
_STAMPS = ("created", "updated")
#: Names an agent writes for a time that no kind need declare: they are `when`.
_TIME_NAMES = frozenset({"date", "time", "day", "datetime", "timestamp"})
#: Node columns ``order`` may name beside the ontology's fields. Without an ``order`` the
#: page is in ``uri`` order — by ref — which no caller names.
_ORDER_COLUMNS = ("id", "title", "type")
#: The node columns a filter may name. ``path`` is a column the store keeps for itself.
FILTER_COLUMNS: frozenset[str] = NODE_FIELD_COLUMNS - {"path"}
#: A ``where`` value naming a lifecycle class starts with this.
CLASS_PREFIX = "@"
_BOOL_TEXT = {"true": "true", "false": "false", "yes": "true", "no": "false"}


@dataclass(frozen=True)
class _Field:
    """What one filterable name means for the kinds in scope."""

    kind: ValueKind
    allowed: tuple[str, ...] | None = None  # enum values; None when any value goes
    order: tuple[str, ...] | None = None  # an ordered enum's values, weakest first
    is_bool: bool = False
    is_list: bool = False
    classes: Mapping[str, tuple[str, ...]] | None = None  # lifecycle classes over the enum
    is_link: bool = False

    @property
    def operators(self) -> tuple[Operator, ...]:
        """The comparisons the compiler accepts for an ordinary value of this field."""
        if self.is_link or self.kind in {"text", "column"} or (self.allowed is not None and self.order is None):
            return ("=", "!=")
        return ("=", "!=", ">", ">=", "<", "<=")


def _kind_of(spec: FieldSpec) -> _Field | None:
    """How ``spec`` compares, or ``None`` for a field no filter can read (object, inline items)."""
    if spec.type in {"object", "list[object]"} or spec.node_kind is not None:
        return None
    if spec.type == "datetime":
        return _Field("time", is_list=spec.is_list)
    if spec.type in {"int", "float"}:
        return _Field("num", is_list=spec.is_list)
    if spec.enum_order is not None:
        return _Field("num", allowed=spec.enum_order, order=spec.enum_order, classes=spec.classes)
    return _Field(
        "text",
        allowed=spec.enum,
        is_bool=spec.type == "bool",
        is_list=spec.is_list,
        classes=spec.classes,
        is_link=spec.link_target is not None,
    )


def _class_kinds(schemas: Mapping[str, EntityType]) -> dict[tuple[str, str], list[str]]:
    """Each ``(field, class)`` the ontology declares, with the kinds that declare it."""
    out: dict[tuple[str, str], list[str]] = {}
    for kind, schema in schemas.items():
        for spec in schema.fields:
            for cls in spec.classes or ():
                out.setdefault((spec.name, cls), []).append(kind)
    return out


def _plain_kinds(by_kind: Mapping[str, Sequence[FieldSpec]]) -> dict[str, list[str]]:
    """Each field, with the kinds that declare it as plain text: no enum, no link."""
    out: dict[str, list[str]] = {}
    for kind, fields in by_kind.items():
        for spec in fields:
            if spec.enum is None and spec.enum_order is None and _kind_of(spec) is not None and not spec.link_target:
                out.setdefault(spec.name, []).append(kind)
    return out


#: The sha256 of each file attached to an entity, as the index holds it: computed, never authored.
_ATTACHMENT_SHA_FIELD = FieldSpec(name=ATTACHMENT_SHA, type="list[string]", required=False)


class QueryShape:
    """The filterable fields of the kinds a query ranges over: some kinds, or all of them."""

    def __init__(self, schemas: Mapping[str, EntityType], type_: str | Sequence[str] | None) -> None:
        names = [type_] if isinstance(type_, str) else list(type_) if type_ is not None else None
        self.type_ = ", ".join(names) if names else None
        # An inline kind (a statement) has nodes of its own but no file kind: its fields
        # are the ones its owners' `list[<inline kind>]` field carries.
        inline = {f.node_kind: f.fields or () for s in schemas.values() for f in s.fields if f.node_kind is not None}
        if names is None:
            by_kind = {k: s.fields for k, s in schemas.items()} | {k: f for k, f in inline.items() if k not in schemas}
        else:
            by_kind = {n: inline[n] if n in inline and n not in schemas else require_type(dict(schemas), n).fields for n in names}
        for kind, fields in by_kind.items():
            schema = schemas.get(kind)
            if schema is not None and (speakers := schema.speaker_fields):
                level = max((f.sensitivity for f in speakers), key=rank)
                by_kind[kind] = (*fields, FieldSpec(name="unmatched_speakers", type="bool", required=False, sensitivity=level))
        # Every kind may hold attachments, and the index keeps each one's sha256 (a2kay-z7pn).
        by_kind = {kind: (*fields, _ATTACHMENT_SHA_FIELD) for kind, fields in by_kind.items()}
        kinds = list(by_kind.values())
        #: Each kind in scope and the fields it declares: what :meth:`lacking` reads.
        self._declared = {kind: {spec.name for spec in fields} for kind, fields in by_kind.items()}
        #: The lifecycle classes the ontology names, by field and class, with the kinds that declare them: what a
        #: `@class` on a field that has none is told (a2kay-6x01.32).
        self._classes = _class_kinds(schemas)
        #: Per field, the kinds in scope that declare it as plain text (no enum, so no classes).
        self._plain = _plain_kinds(by_kind)
        #: Each kind in scope and the fields holding its domain time (`when` reads the first filled).
        self._times = {kind: schemas[kind].time_fields for kind in by_kind if kind in schemas and schemas[kind].time_fields}
        #: The kinds in scope with a time field of their own: one of theirs that left it empty is undated (`order` puts it last).
        self.dated_kinds = tuple(sorted(self._times))
        self._fields: dict[str, list[_Field]] = {}
        self._opaque: set[str] = set()
        #: Each field's declared sensitivity rank, the highest among the kinds in scope.
        self._levels: dict[str, int] = {}
        for fields in kinds:
            for spec in fields:
                if spec.sensitivity is not None:
                    self._levels[spec.name] = max(self._levels.get(spec.name, 0), rank(spec.sensitivity))
                described = _kind_of(spec)
                if described is None:
                    self._opaque.add(spec.name)
                else:
                    self._fields.setdefault(spec.name, []).append(described)
        for name in _STAMPS:
            self._fields[name] = [_Field("time")]
        self._fields[VIRTUAL_TIME_FIELD] = [_Field("when")]
        for column in FILTER_COLUMNS:
            self._fields[column] = [_Field("column")]

    def names(self) -> list[str]:
        return sorted(self._fields)

    def field(self, name: str) -> _Field | None:
        """The one way ``name`` compares across the kinds in scope; text when they disagree."""
        found = self._fields.get(name)
        if not found:
            return None
        kinds = {f.kind for f in found}
        if len(kinds) > 1:
            return _Field("text")
        allowed = None if any(f.allowed is None for f in found) else tuple(dict.fromkeys(v for f in found for v in f.allowed or ()))
        orders = {f.order for f in found}
        classes = {tuple(sorted((k, tuple(v)) for k, v in (f.classes or {}).items())) for f in found}
        return _Field(
            found[0].kind,
            allowed=allowed,
            order=found[0].order if len(orders) == 1 else None,
            is_bool=found[0].is_bool,
            is_list=any(f.is_list for f in found),
            classes=found[0].classes if len(classes) == 1 else None,
            is_link=all(f.is_link for f in found),
        )

    def class_missing(self, name: str, value: str) -> str | None:
        """Why ``value`` (``@live``) names no class of ``name`` for the kinds in scope that declare it as
        plain text, or ``None``. Only a class the ontology gives some kind's field of that name is told:
        a free value that starts with ``@`` (a handle) is a value, not a class."""
        cls = value.removeprefix(CLASS_PREFIX)
        plain = self._plain.get(name)
        if not value.startswith(CLASS_PREFIX) or not plain or (name, cls) not in self._classes:
            return None
        if self.class_skipped(name, value):
            return None
        has = ", ".join(sorted(self._classes[(name, cls)]))
        return (
            f"{value} is a lifecycle class, but {name} of {', '.join(sorted(plain))} is free text and declares no lifecycle classes, "
            f"so it would match nothing; filter on its values, or use {value} on {has}"
        )

    def class_skipped(self, name: str, value: str) -> list[str]:
        """The kinds in scope whose ``name`` is plain text, when some other kind in scope declares the class
        ``value`` (``@live``) on it: the class matches nothing of them, so a wide find runs and says so
        (a2kay-5jyh). Empty when no kind in scope declares the class: then it is :meth:`class_missing`'s refusal."""
        cls = value.removeprefix(CLASS_PREFIX)
        plain = self._plain.get(name)
        if not value.startswith(CLASS_PREFIX) or not plain or (name, cls) not in self._classes:
            return []
        if not any(kind in self._declared for kind in self._classes[(name, cls)]):
            return []
        return sorted(plain)

    def time_hint(self, name: str) -> str | None:
        """For a time-like name no kind declares (``date``), the field that holds the time of the kinds in scope."""
        if name not in _TIME_NAMES or not self._times:
            return None
        held = "; ".join(f"{kind}: {' or '.join(fields)}" for kind, fields in sorted(self._times.items()))
        return f"the time of an entity is `{VIRTUAL_TIME_FIELD}` (every kind's domain time), or the kind's own field ({held})"

    def lacking(self, name: str) -> list[str]:
        """The kinds in scope that do not declare the field ``name``: none of their entities
        holds it. Empty for a node column, a stamp or ``when``, which every entity has."""
        if name in FILTER_COLUMNS or name in _STAMPS or name == VIRTUAL_TIME_FIELD:
            return []
        return sorted(kind for kind, declared in self._declared.items() if name not in declared)

    def level(self, name: str) -> int:
        """The sensitivity rank a field is declared with (its root, for a dotted name); 0 for none."""
        return self._levels.get(name, self._levels.get(name.split(".", 1)[0], 0))

    def opaque(self, name: str) -> bool:
        """Whether ``name`` reaches into free-form data: a dotted path into an object, not a plugin's ``crm.stage``."""
        root = name.split(".", 1)[0]
        return root in self._opaque or ("." in name and name not in self._fields)


#: What a compiled ``Predicate`` carries: a span for a time, a float for a number, a tuple of class members, text otherwise.
type _PredicateValue = str | float | tuple[datetime, datetime] | tuple[str, ...]


def _finding(check: str, field: str, reason: str, **more: object) -> dict[str, object]:
    return {"check": check, "field": field, "reason": reason, **more}


def _typed_value(name: str, op: Operator, value: str, field: _Field) -> tuple[ValueKind, _PredicateValue] | dict[str, object]:  # noqa: PLR0911 — one exit per field kind
    """The value as the store compares it, or the finding that refuses it."""
    kind = field.kind
    if field.is_link:
        return _link_value(name, op, value)
    if value.startswith(CLASS_PREFIX) and field.allowed is not None:
        return _class_value(name, op, value, field)
    if kind in {"time", "when"}:
        span = interval(value)
        if span is None:
            return _finding("type_coerce", name, f"{value!r} is not a time — write {TIME_FORMS}", value=value)
        return kind, span
    if op not in field.operators:
        return _finding("bad_operator", name, f"{name} is not ordered; only = and != apply", value=value, allowed=["=", "!="])
    if field.allowed is not None and value not in field.allowed:
        return _finding(
            "invalid_value", name, f"{value!r} is not one of {', '.join(field.allowed)}", value=value, allowed=list(field.allowed)
        )
    if field.order is not None:
        return "num", float(field.order.index(value))
    if kind == "num":
        try:
            return "num", float(value)
        except ValueError:
            return _finding("type_coerce", name, f"{value!r} is not a number", value=value)
    if field.is_bool:
        canonical = _BOOL_TEXT.get(value.strip().lower())
        if canonical is None:
            return _finding("type_coerce", name, f"{value!r} is not true or false", value=value, allowed=["true", "false"])
        return "text", canonical
    return kind, value


def _link_value(name: str, op: Operator, value: str) -> tuple[ValueKind, _PredicateValue] | dict[str, object]:
    """The entity a link field's value names; the caller resolves the ref or name to a uri, loudly."""
    if op not in {"=", "!="}:
        return _finding("bad_operator", name, f"{name} links to an entity; only = and != apply", value=value, allowed=["=", "!="])
    return "link", value


def _class_value(name: str, op: Operator, value: str, field: _Field) -> tuple[ValueKind, _PredicateValue] | dict[str, object]:
    """``@<class>``: the class's values, or the finding naming the classes there are."""
    classes = field.classes or {}
    members = classes.get(value.removeprefix(CLASS_PREFIX))
    if members is None:
        allowed = [f"{CLASS_PREFIX}{c}" for c in classes]
        reason = f"{value!r} is not a class of {name}" + (f"; its classes are {', '.join(allowed)}" if allowed else "; it declares none")
        return _finding("invalid_value", name, reason, value=value, allowed=allowed)
    if op not in {"=", "!="}:
        return _finding("bad_operator", name, f"{value!r} is a class; only = and != apply", value=value, allowed=["=", "!="])
    return "any", tuple(members)


def _entries(where: Mapping[str, object]) -> tuple[list[tuple[str, Operator, object]], list[dict[str, object]]]:
    """``where`` as ``(field, operator, value)``: ``{"when>=": v}`` and ``{"when": {">=": v}}``
    spell the same condition (mcp-feedback r3 §3: only the first was accepted)."""
    out: list[tuple[str, Operator, object]] = []
    findings: list[dict[str, object]] = []
    for key, value in where.items():
        m = _KEY.match(key)
        name, op = (m["field"], cast("Operator", m["op"] or "=")) if m else (key, cast("Operator", "="))
        if not isinstance(value, Mapping):
            out.append((name, op, value))
            continue
        for inner, v in cast("Mapping[str, object]", value).items():
            if m is None or m["op"] or inner not in _OPERATORS:
                allowed = sorted(_OPERATORS)
                reason = f"{inner!r} is not an operator; use one of {', '.join(allowed)}"
                findings.append(_finding("bad_operator", name, reason, allowed=allowed))
                continue
            out.append((name, cast("Operator", inner), v))
    return out, findings


#: What may stand between a field and its value, glued to the key or as a nested map's key.
_OPERATORS = frozenset({"=", "!=", ">=", ">", "<=", "<"})


def _as_text(value: object) -> str | None:
    """A JSON scalar as the text the store compares; ``None`` for anything else."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return f"{value:g}" if isinstance(value, float) else str(value)
    return value if isinstance(value, str) else None


def compile_where(shape: QueryShape, where: Mapping[str, object] | None) -> list[Predicate]:
    """Each ``where`` entry as a typed predicate; every refusal at once, in one error.

    A value may be text, a number, true/false, or null: ``{"x": null}`` matches an entity
    with no ``x``, ``{"x!=": null}`` one that has it."""
    predicates: list[Predicate] = []
    entries, findings = _entries(where or {})
    for name, op, raw in entries:
        if shape.opaque(name):
            findings.append(
                _finding("not_filterable", name, f"{name} is free-form and not indexed; search its text, or declare the key as a field")
            )
            continue
        field = shape.field(name)
        if field is None:
            hint = shape.time_hint(name)
            reason = f"{name} is not a field of {shape.type_ or 'any kind'}" + (f"; {hint}" if hint else "")
            findings.append(_finding("undeclared_field", name, reason, allowed=shape.names()))
            continue
        if raw is None:
            if op not in {"=", "!="}:
                findings.append(_finding("bad_operator", name, "null takes only = (no value) and != (has a value)", allowed=["=", "!="]))
                continue
            where_held = "link" if field.is_link else "prop"
            predicates.append(Predicate(name, "!=" if op == "=" else "=", "present", where_held))
            continue
        value = _as_text(raw)
        if value is None:
            findings.append(_finding("type_coerce", name, f"{raw!r} is not a value: give text, a number, true/false or null"))
            continue
        if (told := shape.class_missing(name, value)) is not None:
            findings.append(_finding("invalid_value", name, told, value=value))
            continue
        typed = _typed_value(name, op, value, field)
        if isinstance(typed, dict):
            findings.append(typed)
            continue
        kind, typed_value = typed
        predicates.append(Predicate(name, op, kind, typed_value))
    if findings:
        raise _invalid_filter(shape.type_, findings)
    return predicates


def class_skipped_fields(shape: QueryShape, where: Mapping[str, object] | None) -> dict[str, list[str]]:
    """Per field ``where`` gives a lifecycle class, the kinds in scope the class matches nothing of."""
    entries, _ = _entries(where or {})
    out: dict[str, list[str]] = {}
    for name, _op, raw in entries:
        value = _as_text(raw) if raw is not None else None
        if value is not None and (kinds := shape.class_skipped(name, value)):
            out[name] = kinds
    return out


def filtered_fields(where: Mapping[str, object] | None) -> list[str]:
    """The fields ``where`` needs an entity to hold, in order: every one it names but those
    it asks to be missing (``{"due": null}``), which an entity of a kind without them matches."""
    entries, _ = _entries(where or {})
    return list(dict.fromkeys(name for name, op, raw in entries if not (raw is None and op == "=")))


def echo_where(where: Mapping[str, object] | None, predicates: Sequence[Predicate]) -> list[str]:
    """How each ``where`` entry was read, one line each: what a page that found nothing says
    it looked for. ``predicates`` are :func:`compile_where`'s, in its order (a link's value
    resolved to the entity's uri): a lifecycle class reads as its values, a time as the
    bound the comparison uses, a link as the entity it named."""
    entries, _ = _entries(where or {})
    return [_echo(name, op, raw, predicate) for (name, op, raw), predicate in zip(entries, predicates, strict=False)]


def _echo(name: str, op: Operator, raw: object, predicate: Predicate) -> str:
    value = predicate.value
    if predicate.kind == "present":
        return f"{name} {'missing' if predicate.op == '!=' else 'present'}"
    if predicate.kind == "any":
        return f"{name} {'not in' if op == '!=' else 'in'} {', '.join(cast('tuple[str, ...]', value))}"
    if predicate.kind in {"time", "when"}:
        lo, hi = cast("tuple[datetime, datetime]", value)
        if op in {"=", "!="}:
            return f"{name} {'outside' if op == '!=' else 'within'} {_moment(lo)}..{_moment(hi)}"
        cmp, bound = {">=": (">=", lo), ">": (">=", hi), "<": ("<", lo), "<=": ("<", hi)}[op]
        return f"{name} {cmp} {_moment(bound)}"
    if predicate.kind == "link":
        return f"{name} {op} {ref_of(str(value))}"
    return f"{name} {op} {_as_text(raw)}"


def _moment(at: datetime) -> str:
    """A bound as a person writes it: the date alone at midnight."""
    return at.date().isoformat() if at.time() == time(0) else at.isoformat()


def _invalid_filter(type_: str | None, findings: Sequence[dict[str, object]]) -> InvalidFilterError:
    first = findings[0]
    msg = f"{type_ or 'query'}: {first['reason']}"
    return InvalidFilterError(
        msg,
        hint="fix the filter with the values in `details.findings[].allowed`; keys take an operator suffix (`date>=`, `status!=`)",
        details={"type": type_, "findings": list(findings)},
    )


#: The verbs a kind's route may name: reading, never a write.
ROUTE_VERBS = frozenset({"find", "intro", "read"})


def _find_route_problem(schemas: Mapping[str, EntityType], route: RouteSpec) -> str | None:
    """A ``find`` route's arguments, each of the shape ``find`` takes, then through ``find``'s own checks (which raise)."""
    type_, where, order = (route.args.get(key) for key in ("type", "where", "order"))
    kinds = [type_] if isinstance(type_, str) else type_
    names = [name for name in kinds if isinstance(name, str)] if isinstance(kinds, list) else None
    if type_ is not None and (names is None or names != kinds):
        return f"a find route's type must be a kind name or a list of them, not {type_!r}"
    if where is not None and not isinstance(where, dict):
        return f"a find route's where must be a mapping, not {where!r}"
    if order is not None and not isinstance(order, str):
        return f"a find route's order must be a string, not {order!r}"
    shape = QueryShape(schemas, names)
    compile_where(shape, where)
    compile_order(shape, order)
    return None


def route_problem(schemas: Mapping[str, EntityType], route: RouteSpec) -> str | None:
    """Why a kind's ``route`` would not run on these kinds, or ``None``: the closed world, applied to a
    declaration. A ``find`` route's ``type``, ``where`` and ``order`` go through the checks a ``find`` applies
    (a kind, field or ``@class`` that is not there is refused); an ``intro`` route's kinds must exist."""
    if route.verb not in ROUTE_VERBS:
        return f"{route.verb!r} is not a read verb ({', '.join(sorted(ROUTE_VERBS))})"
    try:
        if route.verb == "find":
            return _find_route_problem(schemas, route)
        if route.verb == "intro":
            return _intro_route_problem(schemas, route)
    except AppError as exc:
        return str(exc)
    return None


def _intro_route_problem(schemas: Mapping[str, EntityType], route: RouteSpec) -> str | None:
    """Validate authored intro selectors before advertising an executable route."""
    named = route.args.get("kinds")
    registered = set(schemas) | {f.node_kind for schema in schemas.values() for f in schema.fields if f.node_kind}
    problems = [
        ("kind" in route.args, "intro uses kinds arrays; singular kind is retired"),
        (
            named is not None
            and (
                not isinstance(named, list)
                or not named
                or any(not isinstance(k, str) or k not in registered for k in cast("list[object]", named))
            ),
            "intro kinds must be a nonempty array of canonical registered kinds",
        ),
        (sum(key in route.args for key in ("view", "plugin", "kinds")) > 1, "intro view, plugin and kinds are mutually exclusive"),
        ("group" in route.args and "plugin" not in route.args, "intro group requires plugin"),
        (
            "purpose" in route.args
            and (route.args["purpose"] not in ("read", "write", "both") or not any(k in route.args for k in ("plugin", "kinds"))),
            "intro purpose requires a plugin or kinds and read, write or both",
        ),
    ]
    return next((problem for invalid, problem in problems if invalid), None)


def aspect_predicate(aspect: str, known: Collection[str], type_: str | None = None) -> Predicate:
    """The condition ``find(aspect=…)`` means: the entity has that aspect attached (``aspects`` lists it).

    An aspect no plugin declares is refused with the ones there are.
    """
    if aspect not in known:
        allowed = sorted(known)
        reason = f"{aspect!r} is not an aspect" + (f"; the aspects are {', '.join(allowed)}" if allowed else "; no plugin declares one")
        raise _invalid_filter(type_, [_finding("invalid_value", "aspect", reason, value=aspect, allowed=allowed)])
    return Predicate("aspects", "=", "text", aspect)


def compile_order(shape: QueryShape, order: str | None) -> Sort:
    """``order`` as a :class:`Sort` — ``-`` first for descending; ``None`` is kind, then id with
    numbers in number order."""
    if order is None:
        return Sort("ref", "column")
    descending = order.startswith("-")
    name = order.removeprefix("-")
    if name in _ORDER_COLUMNS:
        return Sort(name, "column", descending)
    field = shape.field(name)
    if field is None or field.kind == "column" or field.is_list or shape.opaque(name):
        allowed = sorted(
            {*_ORDER_COLUMNS, *(n for n in shape.names() if (f := shape.field(n)) is not None and f.kind != "column" and not f.is_list)}
        )
        msg = f"cannot order by {name!r}"
        raise BadOrderError(
            msg,
            hint="order by `when`, `created`, `updated`, `id`, `title` or a scalar field of the kind; prefix `-` for newest first",
            details={"order": order, "allowed": allowed},
        )
    return Sort(name, field.kind, descending, shape.dated_kinds if field.kind == "when" else ())


__all__ = [
    "CLASS_PREFIX",
    "FILTER_COLUMNS",
    "ROUTE_VERBS",
    "QueryShape",
    "aspect_predicate",
    "class_skipped_fields",
    "compile_order",
    "compile_where",
    "echo_where",
    "filtered_fields",
    "route_problem",
]
