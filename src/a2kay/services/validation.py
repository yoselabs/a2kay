"""ValidationService — single source of validation truth.

Per ADR 0006/0008, every router that writes goes through the same validator
instance. The service exposes:

- ``validate_entity(type_, frontmatter, body)`` — schema-level checks.
- ``validate_refs(entity)`` — link-level checks; requires a ``RefResolver``.
- ``validate_vault(filter?)`` — fan out over the whole vault.

The service holds an in-memory ``dict[str, EntityType]`` and a ``RefResolver``
protocol; the graph index (Group 4) implements the resolver. Routers only see
the methods above — never instantiate validators directly.
"""

from __future__ import annotations

import datetime as dt
import io
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol, cast

from any_frontmatter import round_trip_yaml
from any_markdown import Markdown
from atomic_io import atomic_write_text
from jsonschema import Draft202012Validator

from a2kay.core.aspects import plugin_of, removed_keys
from a2kay.core.entity import Entity
from a2kay.core.field_patch import member_label, same_member
from a2kay.core.field_schema import CONTENT_KEYWORDS, TIME_FORMS, field_schema, format_checker
from a2kay.core.field_types import parse as parse_field_type
from a2kay.core.field_types import type_family, type_token_error
from a2kay.core.ids import id_problem
from a2kay.core.link import Link, iter_links, parse_link_fields
from a2kay.core.lists import ITEM_KIND, LIST_KIND, item_field_declarations, item_field_specs
from a2kay.core.schema import WARN_MISSING, children_of, is_unknown_thread
from a2kay.core.sliced import run_sliced
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import parse as parse_uri
from a2kay.core.vault_placement import infer_shape
from a2kay.services.content_checks import NameIndex, entity_findings
from a2kay.services.excerpts import refusals as excerpt_refusals
from a2kay.services.files import documents
from a2kay.services.files.identity import type_of
from a2kay.services.files.parse import unwritten
from a2kay.services.files.walk import iter_indexable
from a2kay.services.findings import Finding
from a2kay.services.ontology_store import base_fields

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Sequence
    from pathlib import Path

    from jsonschema.exceptions import ValidationError as JSONSchemaError
    from jsonschema.protocols import Validator

    from a2kay.core.schema import Aspect, CheckName, EntityType, FieldSpec, Severity
    from a2kay.core.uri import EntityURI
    from a2kay.core.write_scope import WriteScope


# What a kind PROMISES is enforced; what the vault has not caught up to is warned.
# Everything here was "warn" until 2026-08-31, which made the ontology advisory:
# an entity could violate its own kind and still be written (R186#C4). Measured
# before flipping — `graph validate_vault` over K's 6.6k documents reported 0
# broken refs and 0 schema findings against all 10 registered kinds, so turning
# these two to "block" needed no backfill.
DEFAULT_SEVERITY: dict[CheckName, Severity] = {
    # A kind declares a field required; writing an entity without it is the
    # ontology being wrong about its own data. Block.
    "required_field": "block",
    # A body that contradicts its kind (`expected` and empty, `none` and written) is the author and
    # the kind disagreeing about what the kind is FOR. Block, and say what the body is for; a kind
    # that lets a body stay empty in some state says so with a condition's `body: optional` (a
    # refused option). The first save of a document about to be written is one create with a body.
    "body_policy": "block",
    # The rest stay warn, each for its own reason; a write never reports them (ADR 0052):
    #   type_coerce   — a value a write SENDS that does not fit is `wrong_type`, refused; this one
    #                   is a value a file already holds, which the doctor reports.
    #   broken_ref    — a [[wikilink]] or a name in a link field that names nothing yet is a
    #                   supported authoring flow; the indexer binds the pending edge when the target
    #                   appears. A write returns it as a warning (`unbound_link`).
    #   schema_drift  — an unknown kind is refused before validation; this is a kind edited under
    #                   existing entities, the migration case, which the doctor reports.
    "type_coerce": "warn",
    "broken_ref": "warn",
    "schema_drift": "warn",
    "frontmatter_parse": "block",  # always block, per spec
    "id_written_twice": "warn",  # a frontmatter id beside the file name that holds it (ADR 0036, 0050); ratchet posture
    "unplaced_file": "warn",  # a file declaring a kind whose name fits none of its patterns (ADR 0036)
    "relation_as_field": "block",  # a child written as a field: a second way to store it
    "type_mismatch": "warn",  # path vs frontmatter type disagreement (okf-type-rename)
    "schema_shape_mismatch": "warn",  # declared shape ≠ file_pattern's implied shape (D-2); authoring error
    # A link field is the ontology saying "this is an edge" (ADR 0038). A value that
    # cannot be read as a link is no edge at all; a link to a kind the field does not
    # take is a wrong edge. Both are refused. A bare name is not: it is how an agent
    # names a target, and the write resolves it (links-as-values D3). A link to nothing
    # yet is not either: a forward reference is how notes get written.
    "link_format": "block",
    "link_target": "block",
    # A field limited to another field's values (an ask's answer to its options) holds
    # something else: the write is answering a question that was not asked. Block.
    "not_an_option": "block",
    # A set holds each member once (sets-and-nested-links): a second copy of a link is a
    # second edge to one entity, and `remove` would have to be sent twice. Block.
    "duplicate_member": "block",
    # A key the kind does not declare looks like data the ontology supports, and is not
    # (strict-kind-fields). Free-form data has a declared home: `extra`. Block.
    "undeclared_field": "block",
    # A value the field's enum does not list (ontology-v2 D9). `status` is named apart
    # because readers filter on it: an undeclared status makes "what is open" lie.
    "invalid_status": "block",
    "invalid_value": "block",
    # A string longer than the field's `max_length`: the limit is the kind saying so. Block.
    "too_long": "block",
    # A kind's condition names a body section the entity must hold (an experiment's
    # Outcomes before it runs). Block: the condition IS the kind saying so.
    "missing_section": "block",
    # A value a verb write sends that does not fit its field, and a link value naming
    # nothing that can be found (write-values-fit-their-field). Only `validate_input` and
    # the write's link resolution produce them, over what the write sends — never a pass
    # over a whole file, so a file written before the rule still reads, indexes and gates.
    "wrong_type": "block",
    "link_not_found": "block",
    # Content rules (content-homes D3, ADR 0052): each is checked before a write lands and refused
    # with its fix; the doctor runs the same rule over files that arrived without a write.
    "title_markup": "block",
    "path_link": "block",
    "link_label_mismatch": "block",
    "known_key_in_extra": "block",
    # One kind, one parent, one title: a second is the first written twice (`find` before creating).
    "duplicate_entity": "block",
    # The same long body under two entities of a kind: a template body is no crime. Advice only.
    "duplicate_body": "warn",
    "duplicate_alias": "block",  # an alias or handle a second entity in the scope already answers to (ADR 0050)
    # An alias or handle that hides one in a scope around it: a write refuses it unless the entity lists the
    # name in `shadows` (explicit `block` at write, ADR 0072); an entity already holding one is a counted
    # work-down item for the doctor. Info.
    "shadowed_name": "info",
    # A supplied id that is not what the kind's `id.type` says an id is (ADR 0050).
    "invalid_id": "block",
    # A write names a field of a plugin the vault no longer has (ADR 0042 item 11): its fields are
    # kept, and nothing validates new data for them. Block.
    "plugin_not_installed": "block",
    # A list names an item field the vault already types another way: one name, one type. Block.
    "field_type_clash": "block",
    # A `standalone` value holding a pronoun or a relative date (ADR 0055). A write refuses a new observation title
    # that has one; any other kind's value, and the old titles, are a counted work-down row (ADR 0072).
    "unresolved_deictic": "info",
    # Same speaker, near-identical title, nothing linking the two (ADR 0055): advice; the server never merges.
    "near_duplicate": "warn",
    # An entity that says its source is lost (ADR 0062): listed by the doctor as a count to work down. Info.
    "source_lost": "info",
    "source_unpicked": "info",  # a source_lost naming candidate records: pick one into derived_from (a2kay-6x01.30)
    # A cited transcript or written projection with no excerpt, and a quote its text lacks (ADR 0065): advice; never a refusal.
    # The write refuses a new gap on a conversation (`no_excerpt` is the escape); the old ones are a counted work-down list (ADR 0072).
    "excerpt_missing": "info",
    "quote_not_found": "warn",
    # Only record is a doc under the observation's own research, strength above reported (a2kay-ba8o.16): advice.
    "circular_evidence": "warn",
    # A page's stage belongs to another project (ADR 0083): the stage says where the work happened, so it is refused.
    # A page dated outside its stage's range is advice: the range may be the one that is wrong.
    "stage_not_of_project": "block",
    "outside_stage_range": "info",
    # A body or text field naming a file on the writer's machine outside the vault (a2kay-ba8o.22): advice, never a refusal.
    "local_path_outside_vault": "warn",
    # The doctor's structural gap check (a2kay-g0wf.2): places to look, counted as work-down, never a refusal.
    "gap_unsupported": "info",
    "gap_stale_evidence": "info",
    "gap_conflict": "info",
    "gap_cites_done": "info",
    # A call or meeting without the chat it was in (ADR 0065): a thread is optional for it, so the old ones are a counted
    # work-down list, as is a thread written `unknown` (ADR 0072). A chat or an email without one is `required_field`.
    "thread_missing": "info",
    # The migration's stamp (ADR 0065 item 7): the judgements to work down, apart from the reasons written by hand. Info.
    "provenance_predates": "info",
    "expired": "warn",  # a fact past its `expires` date: reported, never rewritten
    "waiting_link": "warn",  # a link field naming no entity yet, listed by the doctor so a name that never binds is seen
    "job_kinds_missing": "info",  # a job waits for a kind the vault does not register: the vault is valid
    "model_budget_exhausted": "warn",  # operator must explicitly budget a model job before it can complete
    "unbound_link": "warn",  # the write's own word for a link kept waiting (ADR 0052 item 5)
    "novelty_unchecked": "warn",  # the novelty check ran on title words only, the search index being cold
    "composition_unknown_type": "warn",  # a schema composes a kind that is not registered (ADR 0027 D-5)
    "pattern_cardinality_mismatch": "warn",  # a schema's file_pattern and cardinality disagree (ADR 0027 D-6)
    # An action item line outside the grammar (ADR 0075): a task lost in a line nobody can read is the data loss this kind exists to
    # prevent, so no write lands with one, old body or new. Block.
    "action_item_line": "block",
    # A first name in a person-names field that several persons answer to (ADR 0076): the writer means one of them, and a
    # task or a quote filed under the wrong Quinn is the silent error this kind of record exists to prevent. Block.
    "ambiguous_name": "block",
    # A track label (me, others, S1) nobody has matched to a person (ADR 0076): the recorder cannot know, so the write lands with advice.
    "unmatched_speaker": "warn",
    # A project tag nothing in the call backs (a2kay-ba8o.35): the bulk pass that tagged 107 calls wrongly left no trace,
    # and the owner may know what the call never says, so the write lands with advice and the doctor lists the rest.
    # Info: the rule reads names only, and calls name their project in words it cannot know ("AoC", a misheard client).
    "project_without_evidence": "info",
}
ALWAYS_BLOCK: frozenset[CheckName] = frozenset({"frontmatter_parse"})

# Checks that block at the GATE (the ratchet over the baseline) while staying
# warn-severity at write time — a write asks "may this document exist", a gate
# asks "may this enter the KB".
#
# Empty since 2026-09-18, and kept as the place where such a check would go.
# `broken_ref` was its only member: a dangling `[[link]]` was writable but not
# committable, on the reasoning that zero broken refs was the bar for the KB.
# That reading is superseded by what a body link IS. Frontmatter is the typed
# row and the body is a text column, so a `[[link]]` in prose is a MENTION, and
# a store does not enforce a foreign key on free text. Blocking on one also made
# an imported vault unusable — a migrated Obsidian vault is largely links to
# notes that were never migrated. Dangling mentions are still reported by
# `validate_vault` and `graph.broken_refs()`, with position and suggestions.
GATE_BLOCK: frozenset[CheckName] = frozenset()

# Written like frontmatter: comments kept, the same indent, a double-spaced string quoted.
_YAML = round_trip_yaml()

# The ratchet baseline maps a vault-relative path to the tuple of accepted,
# pre-existing block-severity check names on that node (D-2).
Baseline = dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class GateViolation:
    """A NEW block-severity violation surfaced by the sync-gate (D-1/D-2).

    Identity is the pair ``(path, check)`` — message text may vary run to run, so
    the baseline (and every equality here) keys on the stable pair only.
    """

    path: str
    check: str


def load_baseline(path: Path) -> Baseline:
    """Load the ratchet baseline read-only; a missing file yields an empty map.

    Never mutates ``path``. A malformed/empty file loads as empty (fail-open on
    the ratchet: a broken baseline grandfathers nothing, so the gate stays strict).
    """
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        raw = _YAML.load(fh)
    if not isinstance(raw, dict):
        return {}
    out: Baseline = {}
    for rel, checks in cast("dict[object, object]", raw).items():
        if isinstance(checks, list):
            out[str(rel)] = tuple(str(c) for c in cast("Sequence[object]", checks))
    return out


def write_baseline(path: Path, mapping: dict[str, list[str]]) -> None:
    """Overwrite the baseline file with ``mapping`` (D-3 seed/re-tighten).

    Only the seed verb calls this; gate evaluation is strictly read-only.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {rel: list(mapping[rel]) for rel in sorted(mapping)}
    # Rendered fully, then written atomically. This file is the RATCHET: a torn
    # write loses the grandfathered findings, which un-grandfathers the whole vault
    # and turns every pre-existing warning into a gate failure at once.
    buf = io.StringIO()
    _YAML.dump(ordered, buf)
    atomic_write_text(path, buf.getvalue())


@dataclass(frozen=True)
class ValidationResult:
    severity: Severity | None  # None means "ok"
    warnings: tuple[Finding, ...] = ()
    errors: tuple[Finding, ...] = ()

    @property
    def is_ok(self) -> bool:
        return self.severity is None

    @property
    def is_block(self) -> bool:
        return self.severity == "block"


BrokenRefReason = str  # "not_found" | "scope_denied" | "wrong_type"


@dataclass(frozen=True)
class BrokenRef:
    source_uri: str
    link_text: str
    position: int
    reason: BrokenRefReason
    suggested_targets: tuple[str, ...] = ()


class RefResolver(Protocol):
    """Implemented by GraphStore in Group 4.

    ``resolve(link_text, source_type)`` returns ``(uri, candidates)``:
    - ``uri``: exact-id match's URI if unambiguous, else ``None``.
    - ``candidates``: list of (uri, score) for ambiguous / fuzzy matches.
    """

    def resolve(
        self, link_text: str, source_type: str, *, kinds: Collection[str] | None = None, scope: str | None = None
    ) -> tuple[str | None, list[tuple[str, float]]]: ...


@dataclass
class VaultReport:
    by_entity: dict[str, list[Finding]] = field(default_factory=dict)
    broken_refs: list[BrokenRef] = field(default_factory=list)
    summary: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class SchemaFinding:
    """A structural problem with a *schema* (not an entity), surfaced by the
    ontology consistency checks (ADR 0027 D-5/D-6). ``check`` is one of
    ``"composition_unknown_type"`` | ``"pattern_cardinality_mismatch"``.
    """

    type_: str
    check: CheckName
    reason: str


# --- schema (ontology) consistency checks -------------------------------------


def check_composition_targets(schema: EntityType, known_types: frozenset[str]) -> list[str]:
    """Reasons for ``parents`` naming a kind that is not registered."""
    return [f"composition_unknown_type:{parent}->{schema.name}" for parent in schema.parents if parent not in known_types]


def _is_sole_child(child_type: str, schemas: Iterable[EntityType]) -> bool:
    """True when ``child_type`` is the only kind under every parent it names — the parent's
    own folder already groups them (``register`` → ``register_item``), so no extra grouping
    folder is needed. False if any parent also holds another kind (``project`` needs
    ``decisions/``, … apart)."""
    all_schemas = list(schemas)
    parents = next((s.parents for s in all_schemas if s.name == child_type), ())
    return bool(parents) and all(children_of(parent, all_schemas) == [child_type] for parent in parents)


def check_pattern_shape(schema: EntityType, all_schemas: list[EntityType]) -> list[str]:
    """Reasons for a ``file_pattern`` inconsistent with being a child.

    A child MUST have a grouping folder segment under ``{parent_path}``. Types that are not
    a child of anything (top-level) are exempt. Design D-5.

    Exception: a child whose parent is *dedicated* to it (the parent holds no other kind,
    so its folder already groups the children — ``register`` → ``register_item``) may sit
    flat, mirroring how ``decision`` uses ``decisions/`` only because ``project`` mixes many kinds.
    """
    if not schema.parents:
        return []
    marker = "{parent_path}/"
    if marker not in schema.file_pattern:
        return []  # cannot assess (child pattern is expected to be parent-rooted)
    suffix = schema.file_pattern.split(marker, 1)[1]
    if "/" not in suffix and not _is_sole_child(schema.name, all_schemas):
        return ["pattern_cardinality_mismatch:missing_grouping_folder"]
    return []


def check_shape_mismatch(schema: EntityType) -> list[str]:
    """Reasons for a declared ``shape`` disagreeing with its ``file_pattern`` (D-2).

    A declared shape MUST
    equal the shape inferred from the pattern; a disagreement (e.g. ``shape: leaf``
    on a ``…/README.md`` container pattern) is a ``schema_shape_mismatch`` finding
    (warn-class: an authoring error, not a data-safety threat — effective behavior
    still follows the pattern).
    """
    inferred = infer_shape(schema.file_pattern)
    if schema.shape == inferred:
        return []
    return [f"schema_shape_mismatch:declared={schema.shape} inferred={inferred}"]


def schema_findings(schemas: dict[str, EntityType]) -> list[SchemaFinding]:
    """Whole-set ontology consistency findings (composition targets + pattern shape + shape↔pattern)."""
    known = frozenset(schemas)
    all_list = list(schemas.values())
    findings: list[SchemaFinding] = []
    for name, schema in schemas.items():
        for reason in check_composition_targets(schema, known):
            findings.append(SchemaFinding(type_=name, check="composition_unknown_type", reason=reason))  # noqa: PERF401
        for reason in check_pattern_shape(schema, all_list):
            findings.append(SchemaFinding(type_=name, check="pattern_cardinality_mismatch", reason=reason))  # noqa: PERF401
        for reason in check_shape_mismatch(schema):
            findings.append(SchemaFinding(type_=name, check="schema_shape_mismatch", reason=reason))  # noqa: PERF401
    return findings


# --- check engines ------------------------------------------------------------


def _severity_for(check: CheckName, schema: EntityType | None) -> Severity:
    if check in ALWAYS_BLOCK:
        return "block"
    if schema and check in schema.validation_overrides:
        return schema.validation_overrides[check]
    return DEFAULT_SEVERITY[check]


def _check_relation_as_field(schema: EntityType, frontmatter: dict[str, Any], child_kinds: Collection[str]) -> list[Finding]:
    """A frontmatter key named after a child kind: a second way to store the child."""
    fields = {f.name for f in schema.fields}
    return [
        Finding("relation_as_field", f"{kind}: a {kind} is stored as a file in this entity's folder, not as a field", field=kind)
        for kind in child_kinds
        if kind in frontmatter and kind not in fields
    ]


def valid_names(schema: EntityType, key: str) -> list[str]:
    """The field names a write could have meant by ``key``, for a refusal to list.

    A prefixed key (``crm.stge``) is met with the aspect fields that attach to the kind, those of
    its plugin first; a bare one with the kind's own fields and then the aspect fields.
    """
    aspect = [f.name for f in schema.fields if f.aspects]
    plugin = plugin_of(key)
    if plugin is not None:
        return [n for n in aspect if n.startswith(f"{plugin}.")] or aspect
    return [*(f.name for f in schema.fields if not f.inherited and not f.aspects), *aspect]


def _taken_by(key: str, kinds: Collection[EntityType]) -> str:
    """``; kinds that take it: a, b`` for the kinds that declare ``key``, else nothing."""
    names = sorted(k.name for k in kinds if any(f.name == key and not f.inherited for f in k.fields))
    return f"; kinds that take {key}: {', '.join(names)}" if names else ""


def _check_undeclared_fields(
    schema: EntityType,
    frontmatter: dict[str, Any],
    child_kinds: Collection[str],
    installed: Collection[str] | None = None,
    kinds: Collection[EntityType] = (),
) -> list[Finding]:
    """A key that is no field of the kind and no key the server owns (strict-kind-fields).

    A key named after a child kind is ``relation_as_field``'s finding, not this one. A prefixed
    key of a plugin that is not installed is kept data (:func:`~a2kay.core.aspects.removed_keys`),
    not an undeclared field; ``installed`` of ``None`` is a caller that does not know the plugins.
    A key some other kind declares says which (``kinds``), so ``no_excerpt`` on a note is not a dead end.
    """
    # `base` is read here too, not only merged by the store: a schema built by hand
    # (a test, a register payload) has not been through `OntologyStore.load`.
    known = {f.name for f in (*schema.fields, *base_fields())} | set(child_kinds)
    kept = set(removed_keys(frontmatter, installed)) if installed is not None else set()
    return [
        Finding(
            "undeclared_field",
            f"{key}: {schema.name} declares no such field — declare it in the kind or leave it out{_taken_by(key, kinds)}",
            field=key,
            facts={"allowed": valid_names(schema, key)},
        )
        for key in frontmatter
        if key not in known and key not in kept
    ]


def _normalize_for_jsonschema(value: Any) -> Any:
    """Coerce YAML-typed scalars to their on-disk JSON shape before field validation.

    ruamel parses ``date: 2026-04-27`` into a Python ``date``/``datetime``; on disk the
    value is an ISO string, so it must be validated as one (else every real ADR date
    false-fails a ``datetime``→string check).

    Containers recurse — BOTH of them. This used to descend into ``list`` and not into
    ``dict``, so a date one level down (a ``datetime`` sub-field of an ``object`` or
    ``list[object]`` field, nested-field-validation) reached jsonschema as a raw
    ``date`` and false-failed ``type: string``. ruamel parses a date wherever it
    appears, so the normalizer has to reach wherever ruamel does.
    """
    if isinstance(value, dt.datetime | dt.date):
        return value.isoformat()
    if isinstance(value, Link):
        return value.anchor  # a link is a string to the schema; what it names is `_check_links`'s
    if isinstance(value, list):
        return [_normalize_for_jsonschema(v) for v in cast("Sequence[object]", value)]
    if isinstance(value, dict):
        # A key is a string in YAML frontmatter, so only values need normalizing.
        # ruamel's CommentedMap is a dict subclass and lands here too; the result is a
        # plain dict, which is right — this value is on its way to jsonschema, never
        # back to disk.
        return {k: _normalize_for_jsonschema(v) for k, v in cast("Mapping[str, object]", value).items()}
    return value


def _check_fields(validator: Validator, schema: EntityType, frontmatter: dict[str, Any]) -> list[Finding]:
    """Field values against the kind's compiled JSON Schema.

    A required field that is absent, ``null`` or without content (``minLength``,
    ``minItems``, ``minProperties``, ``pattern`` — what ``field_schema`` adds to required
    fields) is ``required_field``; every other violation is ``type_coerce`` naming the
    top-level field it lives under, nested required sub-fields included.
    """
    normalized = {k: _normalize_for_jsonschema(v) for k, v in frontmatter.items()}
    required = {f.name for f in schema.fields if f.required}
    missing: list[str] = []
    out: list[Finding] = []
    for err in validator.iter_errors(normalized):
        if err.validator == "required" and not err.path:
            missing.extend(name for name in cast("list[str]", err.validator_value) if name not in normalized)
            continue
        field_name = str(err.path[0]) if err.path else "<frontmatter>"
        about = str(err.path[0]) if err.path else None
        empty = err.validator in CONTENT_KEYWORDS or (err.validator == "type" and err.instance is None)
        if len(err.path) == 1 and field_name in required and empty:
            missing.append(field_name)
            continue
        if err.validator == "maxLength" and len(err.path) == 1:
            limit = cast("int", err.validator_value)
            size = len(str(err.instance))
            out.append(
                Finding(
                    "too_long",
                    f"{field_name}: {size} characters, at most {limit} allowed; shorten it",
                    field=about,
                    facts={"max_length": limit, "length": size},
                )
            )
            continue
        if err.validator == "enum" and len(err.path) == 1:
            allowed = ", ".join(str(v) for v in cast("list[object]", err.validator_value))
            check: CheckName = "invalid_status" if field_name == "status" else "invalid_value"
            facts = {"allowed": list(cast("list[object]", err.validator_value))}
            out.append(Finding(check, f"{field_name}:{err.instance!r} is not one of {allowed}", field=about, facts=facts))
            continue
        out.append(Finding("type_coerce", f"{field_name}:{err.message}", field=about))
    hints = {f.name: f.hint for f in schema.fields if f.hint}
    found = [
        Finding("required_field", f"missing:{name} — {hints[name]}" if name in hints else f"missing:{name}", field=name)
        for name in dict.fromkeys(missing)
    ]
    return [*found, *out]


#: A JSON Schema type, in the words a refusal uses.
_TYPE_WORDS: dict[str, str] = {
    "string": "text",
    "integer": "an integer",
    "number": "a number",
    "boolean": "true or false",
    "array": "a list",
    "object": "a mapping",
}
_SCALAR_WORDS: dict[str, str] = {
    "string": "text",
    "int": "an integer",
    "float": "a number",
    "bool": "true or false",
    "datetime": f"a time: {TIME_FORMS}",
    "object": "a mapping",
}


def _expected(spec: FieldSpec) -> str:
    """The form ``spec``'s field takes, as a refusal names it."""
    if spec.link_target is not None:
        return "a list of links (type/id or names)" if spec.is_list else "one link (type/id or a name)"
    if spec.node_kind is not None:
        return f"a list of {spec.node_kind} items, each a mapping"
    if spec.enum_order is not None:
        return "one of " + ", ".join(spec.enum_order)
    parsed = parse_field_type(spec.type)
    scalar = parsed.scalar if parsed is not None and parsed.scalar is not None else "string"
    if spec.is_list:
        return "a list of mappings" if scalar == "object" else "a list of text"
    return _SCALAR_WORDS[scalar]


def _expected_nested(err: JSONSchemaError) -> str:
    """The form a value inside a list or a mapping takes, from the rule it broke."""
    if err.validator == "format":
        return f"a time: {TIME_FORMS}"
    wanted = err.validator_value
    if isinstance(wanted, str):
        return _TYPE_WORDS.get(wanted, wanted)
    return err.message


def _spec_at(specs: Sequence[FieldSpec], path: Sequence[object]) -> FieldSpec | None:
    """The field a JSON Schema error path ends in; list positions are skipped."""
    found: FieldSpec | None = None
    current: Sequence[FieldSpec] = specs
    for part in path:
        if isinstance(part, int):
            continue
        found = next((f for f in current if f.name == part), None)
        if found is None:
            return None
        current = found.fields or ()
    return found


def _check_input(validator_for: Callable[[Sequence[FieldSpec]], Validator], schema: EntityType, fields: Mapping[str, Any]) -> list[Finding]:
    """``wrong_type`` for each value ``fields`` holds that does not fit its declared field.

    Only the shape a type declares is judged here: a link's target is the link rules', an
    enum's set and a required field's content are ``validate_entity``'s.
    """
    declared = {f.name: f for f in schema.fields}
    out: list[Finding] = []
    checked: list[FieldSpec] = []
    for name, value in fields.items():
        spec = declared.get(name)
        if spec is None or value is None:
            continue
        if spec.link_target is None:
            checked.append(spec.model_copy(update={"required": False}))
        elif spec.is_list != isinstance(value, list):
            expected = _expected(spec)
            out.append(Finding("wrong_type", f"{name}: {_shown(value)} is not {expected}", field=name, facts={"expected": expected}))
    if not checked:
        return out
    normalized = {f.name: _normalize_for_jsonschema(fields[f.name]) for f in checked}
    seen: set[str] = set()
    errors: list[JSONSchemaError] = list(validator_for(checked).iter_errors(normalized))
    for err in sorted(errors, key=lambda e: [str(p) for p in cast("Sequence[object]", e.path)]):
        if not err.path or err.validator not in {"type", "format"}:
            continue
        at = _spec_at(schema.fields, list(err.path))
        if at is not None and at.link_target is not None:
            continue  # a link sub-field's value is `link_format`'s to judge
        where = ".".join(str(p) for p in err.path)
        if where in seen:
            continue
        seen.add(where)
        name = str(err.path[0])
        expected = _expected(declared[name]) if len(err.path) == 1 else _expected_nested(err)
        out.append(Finding("wrong_type", f"{where}: {_shown(err.instance)} is not {expected}", field=name, facts={"expected": expected}))
    return out


def _shown(value: object) -> str:
    """``value`` as a refusal quotes it: a link as it was written, anything else as its repr."""
    return repr(value.anchor) if isinstance(value, Link) else repr(value)


def _has_content(value: object) -> bool:
    """Present with content: what a required field needs (required-means-content)."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return bool(cast("list[object]", value))
    if isinstance(value, dict):
        return bool(cast("dict[str, object]", value))
    return True


def _has_section(body: str, heading: str) -> bool:
    return re.search(rf"^#{{1,6}}\s+{re.escape(heading)}\s*$", body, flags=re.MULTILINE) is not None


def _check_conditions(schema: EntityType, frontmatter: Mapping[str, Any], body: str | None) -> list[Finding]:
    """What a kind requires while a field has a value (ontology-v2 D9)."""
    out: list[Finding] = []
    held = {f.name: f.default for f in schema.fields if f.default is not None} | dict(frontmatter)
    # An absent field a holding rule already requires is a block: the advice counts only what the block lets through.
    blocked = {name for rule in schema.conditions if rule.holds(held) for name in rule.require}
    for rule in schema.conditions:
        if not rule.holds(held):
            continue
        why = f"required when {rule.describe()}"
        hint = f" — {rule.hint}" if rule.hint else ""
        out.extend(
            Finding("required_field", f"missing:{name} ({why}){hint}", field=name)
            for name in rule.require
            if not _has_content(frontmatter.get(name))
        )
        out.extend(
            Finding(WARN_MISSING[name], f"{name} is not given ({why}); name it so a later filing of the same one is recognised", field=name)
            for name in rule.warn
            if name in WARN_MISSING
            and (is_unknown_thread(frontmatter.get(name)) or (name not in blocked and not _has_content(frontmatter.get(name))))
        )
        if rule.require_one_of and not any(_has_content(frontmatter.get(name)) for name in rule.require_one_of):
            out.append(
                Finding("required_field", f"missing:one of {', '.join(rule.require_one_of)} ({why}){hint}", field=rule.require_one_of[0])
            )
        if rule.require_section and not _has_section(body or "", rule.require_section):
            out.append(Finding("missing_section", f"body needs a `## {rule.require_section}` section ({why})"))
        for name, banned in rule.disallow.items():
            value = frontmatter.get(name)
            if value in banned:
                check: CheckName = "invalid_status" if name == "status" else "invalid_value"
                out.append(Finding(check, f"{name}:{value!r} is not allowed when {rule.describe()}", field=name))
    return out


def _check_exactly_one(schema: EntityType, frontmatter: Mapping[str, Any]) -> list[Finding]:
    """An ``exactly_one`` rule: one of its fields has content, not none and not both (ADR 0062)."""
    out: list[Finding] = []
    for rule in schema.exactly_one:
        held = [name for name in rule.fields if _has_content(frontmatter.get(name))]
        if len(held) == 1:
            continue
        options = " or ".join(rule.fields)
        hint = f" — {rule.hint}" if rule.hint else ""
        if held:
            reason = f"give exactly one of {options}, not both: if you have a source, cite it{hint}"
            out.append(Finding("invalid_value", reason, field=held[-1]))
        else:
            out.append(Finding("required_field", f"missing:one of {options}{hint}", field=rule.fields[0]))
    return out


def _check_any_of(schema: EntityType, frontmatter: Mapping[str, Any]) -> list[Finding]:
    """An ``any_of`` rule: at least one of its fields has content (ADR 0065)."""
    out: list[Finding] = []
    for rule in schema.any_of_rules:
        if any(_has_content(frontmatter.get(name)) for name in rule.fields):
            continue
        hint = f" — {rule.hint}" if rule.hint else ""
        out.append(Finding("required_field", f"missing:one of {' or '.join(rule.fields)}{hint}", field=rule.fields[0]))
    return out


def _check_at_most_one(schema: EntityType, frontmatter: Mapping[str, Any]) -> list[Finding]:
    """An ``at_most_one`` rule: not more than one of its fields has content (ADR 0065)."""
    out: list[Finding] = []
    for rule in schema.at_most_one_rules:
        held = [name for name in rule.fields if _has_content(frontmatter.get(name))]
        if len(held) > 1:
            reason = f"give one of {' or '.join(rule.fields)}, not both: if you have a record, cite it; if not, say it is lost"
            out.append(Finding("invalid_value", reason, field=held[-1]))
    return out


def basis_findings(schema: EntityType, frontmatter: Mapping[str, Any]) -> list[Finding]:
    """What the ``exactly_one``, ``any_of`` and ``at_most_one`` rules of ``schema`` find in ``frontmatter``:
    the provenance rules, checked alone so a delete can ask what its cascade would break before it writes."""
    return [*_check_exactly_one(schema, frontmatter), *_check_any_of(schema, frontmatter), *_check_at_most_one(schema, frontmatter)]


def _check_one_of(schema: EntityType, frontmatter: Mapping[str, Any]) -> list[Finding]:
    """A field declaring ``one_of: <list field>`` holds one of that list's values."""
    findings: list[Finding] = []
    for spec in schema.fields:
        if spec.one_of is None or frontmatter.get(spec.name) is None:
            continue
        options = frontmatter.get(spec.one_of)
        if isinstance(options, list) and options and frontmatter[spec.name] not in options:
            reason = f"{spec.name}:{frontmatter[spec.name]!r} is not one of {spec.one_of} {list(options)}"
            findings.append(Finding("not_an_option", reason, field=spec.name))
    return findings


def _check_set_members(specs: Sequence[FieldSpec], values: Mapping[str, Any], kinds: Collection[str], path: str = "") -> list[Finding]:
    """``duplicate_member`` for each member a set holds twice, at every depth: inside an object
    and inside an inline item too. Members match as ``update``'s ``add`` and ``remove`` match them."""
    out: list[Finding] = []
    for spec in specs:
        raw = values.get(spec.name)
        where = f"{path}{spec.name}"
        if spec.is_set and isinstance(raw, list):
            items = cast("list[Any]", raw)
            seen: set[str] = set()
            for i, item in enumerate(items):
                label = member_label(item, spec, kinds)
                if label not in seen and any(same_member(prior, item, spec, kinds) for prior in items[:i]):
                    seen.add(label)
                    reason = f"{where}:{label!r} is in the set twice"
                    out.append(Finding("duplicate_member", reason, field=where, facts={"member": label}))
        if not spec.fields:
            continue
        if isinstance(raw, dict):
            out.extend(_check_set_members(spec.fields, cast("Mapping[str, Any]", raw), kinds, f"{where}."))
        elif spec.node_kind is not None and isinstance(raw, list):
            for i, item in enumerate(cast("list[Any]", raw)):
                if isinstance(item, dict):
                    out.extend(_check_set_members(spec.fields, cast("Mapping[str, Any]", item), kinds, f"{where}.{i}."))
    return out


def _check_links(schema: EntityType, fields: Mapping[str, Any], resolver: RefResolver | None) -> list[Finding]:
    """``link_format`` for a value that cannot be read as a link; ``link_target`` for a link
    whose target is of a kind its field does not take (ADR 0038). A link to nothing is
    neither: a forward reference is allowed.

    The target is the link's own ``type/id`` when it names one. A name is judged by what it
    matches: one match among the accepted kinds is fine, several are ``ambiguous_ref`` (the
    write path's refusal, not this check's), and none there but exactly one outside them is
    a link to the wrong kind.
    """
    out: list[Finding] = []
    for where, spec, value in iter_links(schema.fields, fields):
        if not isinstance(value, Link):
            out.append(Finding("link_format", f"{where}:{value!r} is not a link — write type/id or a name", field=where))
            continue
        kinds = spec.link_kinds
        if kinds is None:
            continue
        target = value.ref if value.ref is not None else _only_match_outside(value.text, kinds, schema.name, resolver)
        if target is not None and target.type not in kinds:
            takes = " or ".join(sorted(kinds))
            facts = {"ref": target.anchor, "actual_kind": target.type, "accepted_kinds": sorted(kinds)}
            out.append(Finding("link_target", f"{where}:takes a {takes}, got a {target.type} ({value.anchor})", field=where, facts=facts))
    return out


def _only_match_outside(text: str, kinds: frozenset[str], source_type: str, resolver: RefResolver | None) -> EntityURI | None:
    """The one entity ``text`` names, when nothing among ``kinds`` answers to it."""
    if resolver is None:
        return None
    inside, candidates = resolver.resolve(text, source_type, kinds=kinds)
    if inside is not None or candidates:
        return None
    uri, _ = resolver.resolve(text, source_type)
    if uri is None:
        return None
    try:
        return parse_uri(uri)
    except InvalidArgumentError:
        return None


def _is_condition_one_of(finding: Finding) -> bool:
    """A kind's ``require_one_of`` condition unmet (``missing:one of a, b (required when …)``): an escape-style rule,
    so a stored entity that already breaks it is not refused for it by an update that leaves it alone (ADR 0072)."""
    return finding.check == "required_field" and finding.reason.startswith("missing:one of") and "(required when" in finding.reason


def blocks_at_write(finding: Finding, type_: str) -> bool:
    """Whether a finding the doctor only counts refuses a write that brings it (ADR 0072): a judgement citing a
    conversation it does not excerpt, and an observation's title that leans on where it was said."""
    if finding.check == "excerpt_missing":
        return str((finding.facts or {}).get("record", "")).startswith("conversation/")
    return finding.check == "unresolved_deictic" and type_ == "observation"


def _aggregate_severity(*severities: Severity | None) -> Severity | None:
    """`block` wins; then `warn`; else None."""
    if any(s == "block" for s in severities):
        return "block"
    if any(s == "warn" for s in severities):
        return "warn"
    return None


# --- service ------------------------------------------------------------------


class SchemaSource(Protocol):
    """Where the kinds come from: the ontology store, read live."""

    @property
    def schemas(self) -> dict[str, EntityType]: ...

    @property
    def aspects(self) -> dict[str, Aspect]: ...

    def installed_plugins(self) -> frozenset[str]: ...


class ValidationService:
    """Single-instance validator over the ontology it is given.

    ``schemas`` is either the ontology store — read on every call, so a kind registered,
    changed, reloaded or deleted after construction is validated as it is now — or a
    fixed mapping, for a caller that validates against a set it built itself. There is
    no second copy to keep in step: a copy is what a `register` call forgot to update.
    """

    def __init__(
        self,
        schemas: SchemaSource | Mapping[str, EntityType] | None = None,
        ref_resolver: RefResolver | None = None,
        baseline_path: Path | None = None,
    ) -> None:
        self._source: SchemaSource | Mapping[str, EntityType] = schemas if schemas is not None else {}
        self._ref_resolver: RefResolver | None = ref_resolver
        # Per-type compiled field validators, each held with the schema it was compiled
        # from: a kind that changed since compiles again.
        self._validator_cache: dict[str, tuple[EntityType, Validator]] = {}
        # Ratchet baseline path (D-2): read-only during gating; the seed verb (D-3)
        # is the only writer. ``None`` disables grandfathering (everything is new).
        self._baseline_path = baseline_path

    # --- the ontology --------------------------------------------------------

    @property
    def _schemas(self) -> Mapping[str, EntityType]:
        source = self._source
        return source if isinstance(source, Mapping) else source.schemas

    def aspects(self) -> Mapping[str, Aspect]:
        """The aspects the installed plugins declare; none for a fixed mapping of kinds."""
        source = self._source
        return {} if isinstance(source, Mapping) else source.aspects

    def installed_plugins(self) -> frozenset[str] | None:
        """The plugins the vault has, or ``None`` when the schemas are a fixed mapping that does not say."""
        source = self._source
        return None if isinstance(source, Mapping) else source.installed_plugins()

    def _field_validator(self, schema: EntityType) -> Validator:
        """Cached JSON Schema validator compiled from ``schema.fields`` (with format checker)."""
        cached = self._validator_cache.get(schema.name)
        if cached is not None and (cached[0] is schema or cached[0].fields == schema.fields):
            return cached[1]
        validator = Draft202012Validator(field_schema(schema.fields), format_checker=format_checker())
        self._validator_cache[schema.name] = (schema, validator)
        return validator

    def schema_for(self, type_: str) -> EntityType | None:
        return self._schemas.get(type_)

    def schemas(self) -> dict[str, EntityType]:
        """The current kinds, keyed by type name.

        Used by whole-vault checks that need pure path→type inference across the
        full ontology (e.g. the ``type_mismatch`` sweep), not a single lookup.
        """
        return dict(self._schemas)

    def set_ref_resolver(self, resolver: RefResolver) -> None:
        """Group 4 wires the graph-backed resolver via this hook."""
        self._ref_resolver = resolver

    def severity_for(self, check: CheckName, type_: str) -> Severity:
        """Resolved severity for ``check`` on ``type_`` (per-type override else default).

        Public wrapper over the internal policy so vault-level findings (e.g. the
        id-mismatch surfaced by ``validate_vault``, which is computed from graph
        nodes, not ``validate_entity``) still honor a type's ``validation_overrides``.
        """
        return _severity_for(check, self._schemas.get(type_))

    def schema_consistency_findings(self) -> list[SchemaFinding]:
        """Whole-ontology composition/pattern findings over the registered schemas
        (ADR 0027 D-5/D-6). Reported as warnings by ``graph.validate_vault``."""
        return schema_findings(dict(self._schemas))

    # --- ratchet baseline + sync-gate (two-gate-validation) ----------------

    def _baseline(self) -> Baseline:
        """The current on-disk baseline, loaded read-only (empty when unwired)."""
        if self._baseline_path is None:
            return {}
        return load_baseline(self._baseline_path)

    def is_grandfathered(self, path: str, check: str) -> bool:
        """True iff ``(path, check)`` is in the ratchet baseline (D-2).

        Read-only: never mutates the baseline file.
        """
        return check in self._baseline().get(path, ())

    def _resolve_type(self, rel_path: str, frontmatter: dict[str, Any]) -> str | None:
        """Resolve a vault-relative path + frontmatter to a type name.

        Uses the file storage's rule (:func:`type_of` — the one the indexer and search
        index also use, so the gate can never drift from them). When no pattern matches, fall back to a declared frontmatter
        ``type`` so the gate can still validate an off-pattern file that names a
        known type.
        """
        identified = type_of(rel_path, frontmatter, self._schemas)
        if identified is not None:
            return identified
        declared = frontmatter.get("type")
        return declared if isinstance(declared, str) else None

    def block_checks(self, rel_path: str, vault_root: Path) -> list[str]:
        """Block-severity check names for a single on-disk node, NO baseline filter.

        Public seed primitive (D-3): :meth:`seed_baseline` maps every vault path
        to this, recording the *current* block violations. The gate (D-2) subtracts
        the baseline on top; this returns the raw set.
        """
        return self._block_checks_for_path(rel_path, vault_root)

    async def seed_baseline(self, vault_root: Path, path: Path, scope: WriteScope) -> dict[str, list[str]]:
        """Seed or re-tighten the ratchet (D-3): every current block violation, written to ``path``.

        Overwrites the file, so a re-run after a cleanup drops entries that no longer apply.
        Returns the ``path -> checks`` map written.

        Reading the whole vault is slices that hold nothing: each file is checked from disk, so a
        write that lands meanwhile is seen or not as a whole, and no writer waits for the scan. Only
        writing the baseline file takes the write scope.
        """
        mapping: dict[str, list[str]] = {}

        def check(file: Path) -> None:
            rel = str(file.relative_to(vault_root))
            checks = self.block_checks(rel, vault_root)
            if checks:
                mapping[rel] = checks

        await run_sliced(iter_indexable(vault_root), check)
        async with scope():
            write_baseline(path, mapping)
            scope.touched(str(path))
        return mapping

    def _block_checks_for_path(self, rel_path: str, vault_root: Path) -> list[str]:
        """Block-severity check names for a single on-disk node (no baseline filter).

        Reads the file FROM DISK so an out-of-band edit is seen. An unparseable
        frontmatter is a ``frontmatter_parse`` block (ALWAYS_BLOCK). A type that
        cannot be resolved falls through to ``validate_entity``'s unknown-type path.
        """
        try:
            doc = documents.read(vault_root / rel_path)
        except documents.DocumentError:
            return ["frontmatter_parse"]
        except OSError:
            return []
        type_ = self._resolve_type(rel_path, doc.frontmatter)
        if type_ is None:
            return []
        result = self.validate_entity(unwritten(type_, doc, self._schemas))
        checks: list[str] = [e.check for e in result.errors]
        # GATE_BLOCK is empty: no check blocks at the gate that does not already
        # block at write time. Kept as the seam a future gate-only check would use.
        return checks

    def gate(self, paths: list[str], *, vault_root: Path) -> list[GateViolation]:
        """Evaluate ``paths`` for NEW block-severity violations (D-1/D-2).

        For each vault-relative path: read from disk, resolve type, run
        ``validate_entity``, keep only block-severity results, and drop any pair
        already grandfathered by the baseline. Warn-severity is never returned.
        """
        baseline = self._baseline()
        out: list[GateViolation] = []
        for rel in paths:
            grandfathered = baseline.get(rel, ())
            out.extend(
                GateViolation(path=rel, check=check) for check in self._block_checks_for_path(rel, vault_root) if check not in grandfathered
            )
        return out

    # --- validate_input ----------------------------------------------------

    def validate_input(self, type_: str, fields: Mapping[str, Any], *, parent: Entity | None = None) -> list[Finding]:
        """``wrong_type`` findings for the values a verb write sends (write-values-fit-their-field).

        Over ``fields`` only — the keys the write names — never the file they land in, so a
        value the file already held does not refuse an update of another field. An unknown
        kind or an undeclared key is ``validate_entity``'s to report.
        """
        schema = self._schemas.get(type_)
        if schema is None:
            return []
        schema = _with_item_fields(schema, parent)

        def validator_for(specs: Sequence[FieldSpec]) -> Validator:
            return Draft202012Validator(field_schema(specs), format_checker=format_checker())

        return [*_check_input(validator_for, schema, fields), *_check_decider(schema.name, fields)]

    def removed_plugin_fields(self, type_: str, fields: Mapping[str, Any]) -> list[Finding]:
        """``plugin_not_installed`` for each prefixed key a write names whose plugin is not installed.

        Such a field is kept as written and refused as a write until the plugin is back (ADR 0042 item 11).
        A null is a write too: it would remove what the plugin's owner expects to find again.
        """
        schema = self._schemas.get(type_)
        installed = self.installed_plugins()
        if schema is None or installed is None:
            return []
        out: list[Finding] = []
        for key in removed_keys(fields, installed):
            plugin = plugin_of(key) or key
            reason = f"{key}: plugin_not_installed — {plugin} is not installed, so its fields are kept and cannot be written"
            out.append(Finding("plugin_not_installed", reason, field=key, facts={"plugin": plugin, "allowed": valid_names(schema, key)}))
        return out

    # --- validate_entity ---------------------------------------------------

    def validate_entity(
        self,
        entity: Entity,
        *,
        parent: Entity | None = None,
        names: NameIndex | None = None,
        held: Entity | None = None,
        writing: bool = False,
    ) -> ValidationResult:
        """The findings for ``entity`` against its kind and the content rules; a list item is also held to its
        list's ``item_fields``.

        ``parent`` is the entity it sits under, which only a ``list_item`` reads: the fields
        its list declares are fields of the item. ``names`` is where the label rule reads the
        names of the entities a link points at — the store's index at write, the walked files in
        the doctor; without it that one rule is skipped. ``held`` is the entity as stored before an
        update: a label it already held is not judged again. ``writing`` is a write asking: a finding the doctor
        only counts (an old gap) refuses the write when the write brings it (:func:`blocks_at_write`, ADR 0072).
        """
        type_, body = entity.type, entity.body
        schema = self._schemas.get(type_)
        if schema is not None:
            schema = _with_item_fields(schema, parent)
        # A caller may hand an entity it built itself; reading its link fields here makes
        # validation take `Link` whichever way the entity arrived. Idempotent on links.
        frontmatter = parse_link_fields(schema.fields, entity.fields, self._schemas.keys()) if schema is not None else entity.fields
        warnings: list[Finding] = []
        errors: list[Finding] = []

        if schema is None:
            # Unknown type: accept-and-flag (spec: validation-service requirement #8).
            sev = _severity_for("schema_drift", None)
            reason = f"unknown_type:{type_}"
            if sev == "block":
                errors.append(Finding(check="schema_drift", reason=reason))
            else:
                warnings.append(Finding(check="schema_drift", reason=reason))
            return ValidationResult(severity=sev, warnings=tuple(warnings), errors=tuple(errors))

        child_kinds = children_of(type_, self._schemas.values())
        findings = [
            *_check_relation_as_field(schema, frontmatter, child_kinds),
            *_check_fields(self._field_validator(schema), schema, frontmatter),
            *_check_links(schema, frontmatter, self._ref_resolver),
            *_check_body_policy(schema, frontmatter, body),
            *_check_one_of(schema, frontmatter),
            *_check_set_members(schema.fields, frontmatter, self._schemas.keys()),
            *_check_undeclared_fields(schema, frontmatter, child_kinds, self.installed_plugins(), self._schemas.values()),
            *_check_conditions(schema, frontmatter, body),
            *_check_exactly_one(schema, frontmatter),
            *_check_any_of(schema, frontmatter),
            *_check_at_most_one(schema, frontmatter),
            *excerpt_refusals(schema, frontmatter),
            *(_check_item_fields(self._schemas.values(), frontmatter) if type_ == LIST_KIND else ()),
            *_check_id(schema, entity.id),
            *entity_findings(
                entity.model_copy(update={"fields": frontmatter}),
                schema,
                self._schemas,
                names,
                held=held,
                item_list=_item_list(schema, parent),
            ),
        ]
        errors, warnings = self._graded(findings, schema, writing=writing, held=held, parent=parent, names=names)

        severity: Severity | None
        if errors:
            severity = "block"
        elif warnings:
            severity = "warn"
        else:
            severity = None
        return ValidationResult(severity=severity, warnings=tuple(warnings), errors=tuple(errors))

    def _graded(
        self,
        findings: Sequence[Finding],
        schema: EntityType,
        *,
        writing: bool,
        held: Entity | None,
        parent: Entity | None,
        names: NameIndex | None,
    ) -> tuple[list[Finding], list[Finding]]:
        """``findings`` split into the ones that refuse and the ones that are told. A write also refuses what the doctor
        only counts when it brings it (:func:`blocks_at_write`), and tells what an update leaves alone of a gap the
        stored entity already had (a ``require_one_of`` rule, :func:`_is_condition_one_of`)."""
        errors: list[Finding] = []
        warnings: list[Finding] = []
        brought: set[str] | None = None
        old_gaps: set[str] | None = None
        for finding in findings:
            if _severity_for(finding.check, schema) == "block":
                if writing and held is not None and _is_condition_one_of(finding):
                    if old_gaps is None:
                        old_gaps = {f.reason for f in _check_conditions(schema, held.fields, held.body) if _is_condition_one_of(f)}
                    (warnings if finding.reason in old_gaps else errors).append(finding)
                else:
                    errors.append(finding)
            elif writing and blocks_at_write(finding, schema.name):
                if brought is None:
                    brought = self._held_reasons(held, schema, parent, names)
                (warnings if finding.reason in brought else errors).append(finding)
            else:
                warnings.append(finding)
        return errors, warnings

    def _held_reasons(self, held: Entity | None, schema: EntityType, parent: Entity | None, names: NameIndex | None) -> set[str]:
        """The reasons of the write-refused findings the entity already had before the write: not the write's to answer for."""
        if held is None:
            return set()
        fields = parse_link_fields(schema.fields, held.fields, self._schemas.keys())
        found = entity_findings(
            held.model_copy(update={"fields": fields}), schema, self._schemas, names, held=held, item_list=_item_list(schema, parent)
        )
        return {f.reason for f in found if blocks_at_write(f, held.type)}

    # --- validate_refs -----------------------------------------------------

    def validate_refs(self, entity: Entity) -> list[BrokenRef]:
        if not entity.id:
            msg = "validate_refs needs a written entity: a broken-ref finding names its source uri"
            raise ValueError(msg)
        if self._ref_resolver is None:
            return []
        broken: list[BrokenRef] = []
        for position, link_text in _iter_wikilinks(entity.body):
            uri, candidates = self._ref_resolver.resolve(link_text, entity.type)
            if uri is not None:
                continue
            reason: BrokenRefReason = "not_found"
            broken.append(
                BrokenRef(
                    source_uri=str(entity.ref),
                    link_text=link_text,
                    position=position,
                    reason=reason,
                    suggested_targets=tuple(c for c, _ in candidates),
                ),
            )
        return broken

    # --- validate_vault ----------------------------------------------------

    def validate_vault(self, entities: Iterable[Entity]) -> VaultReport:
        """Aggregate schema and ref checks over ``entities``.

        One iterable, not two. It used to take `(type, frontmatter, body)` triples
        for the schema checks plus a parallel `refs` list for the link checks,
        because no single shape carried both frontmatter and a uri. `Entity` does,
        so a caller walks the vault once and builds one list. An entity with no
        uri is skipped by the ref pass rather than refused — it has no address to
        report a broken link against.
        """
        report = VaultReport()
        entities = list(entities)
        sits_in = {str(e.ref): e for e in entities if e.id}
        for entity in entities:
            result = self.validate_entity(entity, parent=sits_in.get(str(entity.parent)))
            uri_key = str(entity.ref) if entity.id else f"kay://entity/{entity.type}/?"
            if result.warnings or result.errors:
                report.by_entity[uri_key] = list(result.warnings) + [Finding(check=e.check, reason=e.reason) for e in result.errors]
            for w in result.warnings:
                report.summary[w.check] = report.summary.get(w.check, 0) + 1
            for e in result.errors:
                report.summary[e.check] = report.summary.get(e.check, 0) + 1

        for entity in entities:
            if not entity.id:
                continue
            broken = self.validate_refs(entity)
            report.broken_refs.extend(broken)
            if broken:
                report.summary["broken_ref"] = report.summary.get("broken_ref", 0) + len(broken)
        return report


# --- helpers ------------------------------------------------------------------


#: Roles an agent may put in ``decided_by`` that name no person. An unmatched name would be kept as text and
#: bind to whoever appears under it, so they are refused by name.
_NOT_A_DECIDER = frozenset({"owner", "session"})


def _check_decider(kind: str, fields: Mapping[str, Any]) -> list[Finding]:
    """``decided_by`` names a person; "owner" and "session" are refused with the way to file the choice instead."""
    value = fields.get("decided_by") if kind == "decision" else None
    if not isinstance(value, str) or value.strip("[] ").lower() not in _NOT_A_DECIDER:
        return []
    reason = f"decided_by: '{value}' is not a person — link the person who decided, or file an option or a question until someone decides"
    return [Finding("invalid_value", reason, field="decided_by")]


def _check_id(schema: EntityType, id_: str) -> list[Finding]:
    """``invalid_id`` for an id that is not what the kind's ``id.type`` says an id is (ADR 0050)."""
    problem = id_problem(schema, id_) if id_ else None
    return [Finding("invalid_id", problem, field="id", facts={"id_type": schema.id.type})] if problem else []


def _item_list(schema: EntityType, parent: Entity | None) -> Entity | None:
    """The list a ``list_item`` sits in; ``None`` for anything else."""
    return parent if schema.name == ITEM_KIND and parent is not None and parent.type == LIST_KIND else None


def _with_item_fields(schema: EntityType, parent: Entity | None) -> EntityType:
    """``schema`` with the item fields of the list it sits in, when it is a ``list_item`` and ``parent`` is that list."""
    if schema.name != ITEM_KIND or parent is None or parent.type != LIST_KIND:
        return schema
    return schema.model_copy(update={"fields": (*schema.fields, *item_field_specs(parent.fields))})


def _check_item_fields(schemas: Iterable[EntityType], frontmatter: Mapping[str, Any]) -> list[Finding]:
    """A list's ``item_fields`` that the vault could not hold: a type outside the grammar, or a name typed otherwise.

    A field name has one type across the vault (ADR 0042 item 14), so an item field is held to
    the type any kind gives that name. A name no kind declares is free.
    """
    typed: dict[str, tuple[str, str]] = {}
    for schema in sorted(schemas, key=lambda s: s.name):
        for spec in schema.fields:
            typed.setdefault(spec.name, (schema.name, spec.type))
    out: list[Finding] = []
    for declared in item_field_declarations(frontmatter):
        name, type_ = declared["name"], declared["type"]
        problem = type_token_error(type_)
        if problem is not None:
            out.append(Finding("invalid_value", f"item_fields: {name}: {problem}", field="item_fields"))
            continue
        held = typed.get(name)
        if held is not None and type_family(held[1]) != type_family(type_):
            reason = (
                f"item_fields: {name} is {type_} here but {held[1]} in {held[0]}; "
                "a field name has one type across the vault, so name it differently"
            )
            out.append(Finding("field_type_clash", reason, field="item_fields", facts={"name": name, "kind": held[0], "type": held[1]}))
    return out


def _check_body_policy(schema: EntityType, frontmatter: Mapping[str, Any], body: str) -> Iterable[Finding]:
    """Whether the body agrees with what the kind says its body is for.

    Only the two policies that assert something are checked; ``optional`` asserts
    nothing by definition. An ``expected`` body may stay empty while a condition
    declaring ``body: optional`` holds.
    """
    policy = schema.body_policy
    written = bool(body.strip())
    if policy == "none" and written:
        yield Finding("body_policy", f"body: {schema.name} is described by its fields (body: none); leave the body out", field="body")
    elif policy == "expected" and not written and not schema.body_may_be_empty(frontmatter):
        yield Finding("body_policy", body_expected(schema), field="body")


def body_expected(schema: EntityType) -> str:
    """The refusal of an empty body: what the body is for, and the states in which it may stay empty."""
    sections = body_sections(schema.guidance)
    shown = f" ({sections})" if sections else ""
    reason = f"body: {schema.name} content belongs in the body{shown}, which is empty (body: expected); write one"
    exceptions = [rule.state() for rule in schema.conditions if rule.body == "optional"]
    if exceptions:
        reason += " — or set " + "; or ".join(exceptions) + ", and the body may stay empty"
    return reason


def body_sections(guidance: str) -> str | None:
    """The sections a kind's guidance names for its body (``Body sections: A, B, C.``), else ``None``."""
    match = re.search(r"Body sections:\s*(.+?)\.(?:\s|$)", " ".join(guidance.split()))
    return match.group(1).strip() if match else None


def _iter_wikilinks(body: str) -> Iterable[tuple[int, str]]:
    """Yield ``(position, link_text)`` for each wikilink in ``body`` (shared grammar,
    skipping code-span examples via ``any_markdown``)."""
    for link in Markdown(body).wikilinks:
        yield link.span[0], link.anchor


__all__ = [
    "ALWAYS_BLOCK",
    "DEFAULT_SEVERITY",
    "Baseline",
    "BrokenRef",
    "Entity",
    "Finding",
    "GateViolation",
    "RefResolver",
    "SchemaFinding",
    "ValidationResult",
    "ValidationService",
    "VaultReport",
    "body_expected",
    "body_sections",
    "check_composition_targets",
    "check_pattern_shape",
    "check_shape_mismatch",
    "load_baseline",
    "schema_findings",
    "write_baseline",
]
