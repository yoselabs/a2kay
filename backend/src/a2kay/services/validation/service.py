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
    def __init__(
        self,
        schemas: SchemaSource | Mapping[str, EntityType] | None = None,
        ref_resolver: RefResolver | None = None,
        baseline_path: Path | None = None,
    ) -> None:
        self._source: SchemaSource | Mapping[str, EntityType] = schemas if schemas is not None else {}
        self._ref_resolver: RefResolver | None = ref_resolver
        self._validator_cache: dict[str, tuple[EntityType, Validator]] = {}
        self._baseline_path = baseline_path

    @property
    def _schemas(self) -> Mapping[str, EntityType]:
        source = self._source
        return source if isinstance(source, Mapping) else source.schemas

    def aspects(self) -> Mapping[str, Aspect]:
        source = self._source
        return {} if isinstance(source, Mapping) else source.aspects

    def installed_plugins(self) -> frozenset[str] | None:
        source = self._source
        return None if isinstance(source, Mapping) else source.installed_plugins()

    def _field_validator(self, schema: EntityType) -> Validator:
        cached = self._validator_cache.get(schema.name)
        if cached is not None and (cached[0] is schema or cached[0].fields == schema.fields):
            return cached[1]
        validator = Draft202012Validator(field_schema(schema.fields), format_checker=format_checker())
        self._validator_cache[schema.name] = (schema, validator)
        return validator

    def schema_for(self, type_: str) -> EntityType | None:
        return self._schemas.get(type_)

    def schemas(self) -> dict[str, EntityType]:
        return dict(self._schemas)

    def set_ref_resolver(self, resolver: RefResolver) -> None:
        self._ref_resolver = resolver

    def severity_for(self, check: CheckName, type_: str) -> Severity:
        return severity_for(check, self._schemas.get(type_))

    def schema_consistency_findings(self) -> list[SchemaFinding]:
        return schema_findings(dict(self._schemas))

    def _baseline(self) -> Baseline:
        if self._baseline_path is None:
            return {}
        return load_baseline(self._baseline_path)

    def is_grandfathered(self, path: str, check: str) -> bool:
        return check in self._baseline().get(path, ())

    def _resolve_type(self, rel_path: str, frontmatter: dict[str, object]) -> str | None:
        identified = type_of(rel_path, frontmatter, self._schemas)
        if identified is not None:
            return identified
        declared = frontmatter.get("type")
        return declared if isinstance(declared, str) else None

    def block_checks(self, rel_path: str, vault_root: Path) -> list[str]:
        return self._block_checks_for_path(rel_path, vault_root)

    async def seed_baseline(self, vault_root: Path, path: Path, scope: WriteScope) -> dict[str, list[str]]:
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
        return checks

    def gate(self, paths: list[str], *, vault_root: Path) -> list[GateViolation]:
        baseline = self._baseline()
        out: list[GateViolation] = []
        for rel in paths:
            grandfathered = baseline.get(rel, ())
            out.extend(
                GateViolation(path=rel, check=check) for check in self._block_checks_for_path(rel, vault_root) if check not in grandfathered
            )
        return out

    def validate_input(self, type_: str, fields: Mapping[str, object], *, parent: Entity | None = None) -> list[Finding]:
        schema = self._schemas.get(type_)
        if schema is None:
            return []
        schema = with_item_fields(schema, parent)

        def validator_for(specs: Sequence[FieldSpec]) -> Validator:
            return Draft202012Validator(field_schema(specs), format_checker=format_checker())

        return [*check_input(validator_for, schema, fields), *check_decider(schema.name, fields)]

    def removed_plugin_fields(self, type_: str, fields: Mapping[str, object]) -> list[Finding]:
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

    def validate_entity(
        self,
        entity: Entity,
        *,
        parent: Entity | None = None,
        names: NameIndex | None = None,
        held: Entity | None = None,
        writing: bool = False,
    ) -> ValidationResult:
        type_, body = entity.type, entity.body
        schema = self._schemas.get(type_)
        if schema is not None:
            schema = with_item_fields(schema, parent)
        frontmatter = parse_link_fields(schema.fields, entity.fields, self._schemas.keys()) if schema is not None else entity.fields
        warnings: list[Finding] = []
        errors: list[Finding] = []

        if schema is None:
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
        if held is None:
            return set()
        fields = parse_link_fields(schema.fields, held.fields, self._schemas.keys())
        found = entity_findings(
            held.model_copy(update={"fields": fields}), schema, self._schemas, names, held=held, item_list=item_list(schema, parent)
        )
        return {f.reason for f in found if blocks_at_write(f, held.type)}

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

    def validate_vault(self, entities: Iterable[Entity]) -> VaultReport:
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
    for link in Markdown(body).wikilinks:
        yield link.span[0], link.anchor
