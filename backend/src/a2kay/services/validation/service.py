"""ValidationService: one validator over the ontology it is given, the verbs' single source of validation truth."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from any_markdown import Markdown
from jsonschema import Draft202012Validator

from a2kay.core.link import parse_link_fields
from a2kay.core.schema import children_of
from a2kay.core.schema.aspects import plugin_of, removed_keys
from a2kay.core.schema.field_schema import field_schema, format_checker
from a2kay.core.schema.lists import LIST_KIND
from a2kay.core.sliced import run_sliced
from a2kay.services.content_checks import entity_findings
from a2kay.services.excerpts import NameIndex
from a2kay.services.excerpts import refusals as excerpt_refusals
from a2kay.services.findings import Finding
from a2kay.vaultfiles import documents
from a2kay.vaultfiles.identity import type_of
from a2kay.vaultfiles.parse import unwritten
from a2kay.vaultfiles.walk import iter_indexable

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from pathlib import Path

    from jsonschema.protocols import Validator

    from a2kay.core.entity import Entity
    from a2kay.core.schema import Aspect, CheckName, EntityType, FieldSpec, Severity
    from a2kay.core.writes.write_scope import WriteScope

from a2kay.services.validation.baseline import Baseline, GateViolation, load_baseline, write_baseline
from a2kay.services.validation.field_checks import (
    check_decider,
    check_fields,
    check_id,
    check_item_fields,
    check_one_of,
    check_relation_as_field,
    check_set_members,
    check_undeclared_fields,
    item_list,
    valid_names,
    with_item_fields,
)
from a2kay.services.validation.input_checks import check_input
from a2kay.services.validation.link_checks import check_links
from a2kay.services.validation.results import (
    BrokenRef,
    BrokenRefReason,
    RefResolver,
    SchemaFinding,
    SchemaSource,
    ValidationResult,
    VaultReport,
)
from a2kay.services.validation.rule_checks import (
    check_any_of,
    check_at_most_one,
    check_body_policy,
    check_conditions,
    check_exactly_one,
)
from a2kay.services.validation.schema_checks import schema_findings
from a2kay.services.validation.severity import blocks_at_write, is_condition_one_of, severity_for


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
        return severity_for(check, self._schemas.get(type_))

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

    def _resolve_type(self, rel_path: str, frontmatter: dict[str, object]) -> str | None:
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

    def validate_input(self, type_: str, fields: Mapping[str, object], *, parent: Entity | None = None) -> list[Finding]:
        """``wrong_type`` findings for the values a verb write sends (write-values-fit-their-field).

        Over ``fields`` only — the keys the write names — never the file they land in, so a
        value the file already held does not refuse an update of another field. An unknown
        kind or an undeclared key is ``validate_entity``'s to report.
        """
        schema = self._schemas.get(type_)
        if schema is None:
            return []
        schema = with_item_fields(schema, parent)

        def validator_for(specs: Sequence[FieldSpec]) -> Validator:
            return Draft202012Validator(field_schema(specs), format_checker=format_checker())

        return [*check_input(validator_for, schema, fields), *check_decider(schema.name, fields)]

    def removed_plugin_fields(self, type_: str, fields: Mapping[str, object]) -> list[Finding]:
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
            schema = with_item_fields(schema, parent)
        # A caller may hand an entity it built itself; reading its link fields here makes
        # validation take `Link` whichever way the entity arrived. Idempotent on links.
        frontmatter = parse_link_fields(schema.fields, entity.fields, self._schemas.keys()) if schema is not None else entity.fields
        warnings: list[Finding] = []
        errors: list[Finding] = []

        if schema is None:
            # Unknown type: accept-and-flag (spec: validation-service requirement #8).
            sev = severity_for("schema_drift", None)
            reason = f"unknown_type:{type_}"
            if sev == "block":
                errors.append(Finding(check="schema_drift", reason=reason))
            else:
                warnings.append(Finding(check="schema_drift", reason=reason))
            return ValidationResult(severity=sev, warnings=tuple(warnings), errors=tuple(errors))

        child_kinds = children_of(type_, self._schemas.values())
        findings = [
            *check_relation_as_field(schema, frontmatter, child_kinds),
            *check_fields(self._field_validator(schema), schema, frontmatter),
            *check_links(schema, frontmatter, self._ref_resolver),
            *check_body_policy(schema, frontmatter, body),
            *check_one_of(schema, frontmatter),
            *check_set_members(schema.fields, frontmatter, self._schemas.keys()),
            *check_undeclared_fields(schema, frontmatter, child_kinds, self.installed_plugins(), self._schemas.values()),
            *check_conditions(schema, frontmatter, body),
            *check_exactly_one(schema, frontmatter),
            *check_any_of(schema, frontmatter),
            *check_at_most_one(schema, frontmatter),
            *excerpt_refusals(schema, frontmatter),
            *(check_item_fields(self._schemas.values(), frontmatter) if type_ == LIST_KIND else ()),
            *check_id(schema, entity.id),
            *entity_findings(
                entity.model_copy(update={"fields": frontmatter}),
                schema,
                self._schemas,
                names,
                held=held,
                item_list=item_list(schema, parent),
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
        stored entity already had (a ``require_one_of`` rule, :func:`is_condition_one_of`)."""
        errors: list[Finding] = []
        warnings: list[Finding] = []
        brought: set[str] | None = None
        old_gaps: set[str] | None = None
        for finding in findings:
            if severity_for(finding.check, schema) == "block":
                if writing and held is not None and is_condition_one_of(finding):
                    if old_gaps is None:
                        old_gaps = {f.reason for f in check_conditions(schema, held.fields, held.body) if is_condition_one_of(f)}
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
            held.model_copy(update={"fields": fields}), schema, self._schemas, names, held=held, item_list=item_list(schema, parent)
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


def _iter_wikilinks(body: str) -> Iterable[tuple[int, str]]:
    """Yield ``(position, link_text)`` for each wikilink in ``body`` (shared grammar,
    skipping code-span examples via ``any_markdown``)."""
    for link in Markdown(body).wikilinks:
        yield link.span[0], link.anchor
