from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.core import lock_drift
from a2kay.core.calls.call_context import CLI_PRINCIPAL, current_call
from a2kay.core.schema.aspects import plugin_of, removed_keys
from a2kay.core.sensitivity import FULL
from a2kay.core.uri import canonical_id
from a2kay.core.uri import parse as parse_uri
from a2kay.core.vault.attachments import attachments_dir
from a2kay.services.content_checks import EntityNames, content_findings, short_ref
from a2kay.services.gaps import gap_findings
from a2kay.services.graph.indexer import ids_written_twice, type_mismatches
from a2kay.services.jobs.budgets import budget_findings
from a2kay.services.jobs.manifest import discover_all as discover_jobs
from a2kay.services.jobs.manifest import missing_kinds
from a2kay.vaultfiles.walk import entity_of, iter_indexable, read_document, unplaced
from a2kay.wire.models import BrokenRefRow, SchemaFindingRow, ValidateVaultReport

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from a2kay.core.entity import Entity
    from a2kay.services.graph.store import Edge, GraphReads
    from a2kay.services.jobs.budgets import BudgetStatus
    from a2kay.services.validation import ValidationService
    from a2kay.wire.models.intro import JobWarning


class GraphChecks:
    _graph: GraphReads
    _validation: ValidationService
    _vault: Path
    _jobs_dir: Path | None
    _budget_status: Callable[[], list[BudgetStatus]]
    job_warnings: Callable[[], list[JobWarning]] = list

    @staticmethod
    def diagnostic_report(report: ValidateVaultReport) -> ValidateVaultReport:
        call = current_call()
        if call is None or call.principal == CLI_PRINCIPAL:
            return report
        return report.model_copy(
            update={
                "broken_refs": [],
                "schema_findings": [
                    row
                    if row.check in {"stuck_job", "sync_stopped", "model_budget_exhausted"}
                    else row.model_copy(update={"reason": "vault finding; the owner should run `a2kay doctor` locally for details"})
                    for row in report.schema_findings
                ],
            }
        )

    def _broken_row(self, edge: Edge) -> BrokenRefRow:
        _, candidates = self._graph.resolve(edge.text or "", "unknown")
        refs = sorted(uri.removeprefix("kay://entity/") for uri, _score in candidates)
        if refs:
            return BrokenRefRow(source_uri=edge.source_uri, link_text=edge.text, reason="ambiguous", candidates=refs)
        return BrokenRefRow(source_uri=edge.source_uri, link_text=edge.text, reason="not_found")

    def _check_vault(self) -> ValidateVaultReport:
        broken = self._graph.broken_refs()
        rows = [self._broken_row(e) for e in broken]
        findings = self._validation.schema_consistency_findings()
        finding_rows = [
            SchemaFindingRow(
                type=f.type_,
                check=f.check,
                reason=f.reason,
                severity=self._validation.severity_for(f.check, f.type_),
            )
            for f in findings
        ]
        for node, fm_id, path_id in ids_written_twice(self._graph.all_nodes(visibility=FULL), self._validation.schema_for):
            disagree = "; they disagree" if canonical_id(fm_id) != canonical_id(path_id) else ""
            finding_rows.append(
                SchemaFindingRow(
                    type=node.type,
                    check="id_written_twice",
                    reason=f"{node.uri}: frontmatter_id={fm_id} name_id={path_id}{disagree} (the name wins)",
                    severity=self._validation.severity_for("id_written_twice", node.type),
                ),
            )
        placed = {n.path for n in self._graph.all_nodes(visibility=FULL) if n.path}
        for rel, type_, pattern in unplaced(self._vault, self._validation.schemas(), placed):
            finding_rows.append(
                SchemaFindingRow(
                    type=type_,
                    check="unplaced_file",
                    reason=f"{rel}: declares type {type_} but its name fits no {type_} pattern ({pattern})",
                    severity=self._validation.severity_for("unplaced_file", type_),
                ),
            )
        for node, fm_type, path_type in type_mismatches(self._graph.all_nodes(visibility=FULL), self._validation.schemas()):
            finding_rows.append(
                SchemaFindingRow(
                    type=path_type,
                    check="type_mismatch",
                    reason=f"{node.uri}: frontmatter_type={fm_type} path_type={path_type} (path wins)",
                    severity=self._validation.severity_for("type_mismatch", node.type),
                ),
            )
        today = datetime.now(UTC).date().isoformat()
        finding_rows.extend(
            SchemaFindingRow(
                type=node.type,
                check="expired",
                reason=f"{node.uri}: expired on {expires[:10]}",
                severity=self._validation.severity_for("expired", node.type),
            )
            for node in self._graph.all_nodes(visibility=FULL)
            for expires in self._graph.props_for(node.uri).get("expires", [])
            if expires[:10] < today
        )
        finding_rows.extend(
            SchemaFindingRow(
                type=parse_uri(e.source_uri).type,
                check="waiting_link",
                reason=f"{e.source_uri.removeprefix('kay://entity/')}: {e.edge_type} names {e.text!r}, which is no entity yet",
                severity=self._validation.severity_for("waiting_link", parse_uri(e.source_uri).type),
            )
            for e in self._graph.waiting_refs()
        )
        registered = set(self._validation.schemas())
        for record in discover_jobs(self._jobs_dir) if self._jobs_dir is not None else ():
            missing = missing_kinds(record.meta, registered) if record.meta is not None else ()
            if missing:
                finding_rows.append(
                    SchemaFindingRow(
                        type="job",
                        check="job_kinds_missing",
                        reason=f"{record.path.name}: needs {', '.join(missing)}, not registered — the job is skipped",
                        severity=self._validation.severity_for("job_kinds_missing", "job"),
                    ),
                )
        summary = {"broken_ref": len(broken)}
        for row in finding_rows:
            summary[row.check] = summary.get(row.check, 0) + 1
        return ValidateVaultReport(broken_refs=rows, schema_findings=finding_rows, summary=summary)

    def _lint_every_file(self, report: ValidateVaultReport) -> ValidateVaultReport:
        rows = list(report.schema_findings)
        schemas = self._validation.schemas()
        read: list[Entity] = []
        folders: dict[str, Path] = {}
        for path in iter_indexable(self._vault):
            rel = path.relative_to(self._vault).as_posix()
            doc = read_document(self._vault, rel)
            if doc is None:
                rows.append(
                    SchemaFindingRow(
                        type="file",
                        check="frontmatter_parse",
                        reason=f"{rel}: frontmatter does not parse",
                        severity=self._validation.severity_for("frontmatter_parse", "file"),
                    )
                )
                continue
            entity = entity_of(self._vault, rel, doc, schemas)
            if entity is None:
                continue
            read.append(entity)
            folders[short_ref(entity)] = attachments_dir(self._vault / rel)
        sits_in = {str(e.ref): e for e in read}
        names = EntityNames(read, schemas, folders, self._vault)
        missing: dict[str, dict[str, int]] = {}
        for entity in read:
            result = self._validation.validate_entity(entity, parent=sits_in.get(str(entity.parent)), names=names)
            for lacking in {f.field for f in result.errors if f.check == "required_field" and f.field}:
                held = missing.setdefault(entity.type, {})
                held[lacking] = held.get(lacking, 0) + 1
            rows.extend(
                SchemaFindingRow(
                    type=entity.type,
                    check=f.check,
                    reason=f"{entity.ref}: {f.reason}",
                    severity=self._validation.severity_for(f.check, entity.type),
                )
                for f in (*result.warnings, *result.errors)
            )
        rows.extend(self._removed_plugin_notes(read))
        warnings = self.job_warnings()
        warned = {w.subject for w in warnings}
        rows.extend(budget_findings([b for b in self._budget_status() if b.job not in warned]))
        rows.extend(
            SchemaFindingRow(
                type="job" if w.subject != "sync" else "sync",
                check="stuck_job" if w.subject != "sync" else "sync_stopped",
                reason=w.message,
                severity="warn",
            )
            for w in warnings
        )
        rows.extend(
            SchemaFindingRow(type=f.type, check=f.check, reason=f.reason, severity=self._validation.severity_for(f.check, f.type))
            for f in (*content_findings(read, schemas), *gap_findings(read, schemas))
        )
        summary = {"broken_ref": len(report.broken_refs)}
        for row in rows:
            summary[row.check] = summary.get(row.check, 0) + 1
        return ValidateVaultReport(
            broken_refs=report.broken_refs,
            schema_findings=rows,
            summary=summary,
            missing={k: dict(sorted(v.items())) for k, v in sorted(missing.items())},
            dependency_mismatches=self._dependency_mismatches(),
        )

    @staticmethod
    def _dependency_mismatches() -> list[str]:
        named = os.environ.get("A2KAY_LOCK_FILE")
        drift = lock_drift.check(Path(named) if named else lock_drift.find_lock())
        return [f"{m.name}: installed {m.installed}, uv.lock pins {' or '.join(m.locked)}" for m in drift.mismatches]

    def _removed_plugin_notes(self, entities: Sequence[Entity]) -> list[SchemaFindingRow]:
        installed = self._validation.installed_plugins()
        if installed is None:
            return []
        kept: dict[str, tuple[set[str], set[str]]] = {}
        for entity in entities:
            for key in removed_keys(entity.fields, installed):
                fields, holders = kept.setdefault(plugin_of(key) or key, (set(), set()))
                fields.add(key)
                holders.add(str(entity.ref))
        return [
            SchemaFindingRow(
                type="plugin",
                check="plugin_not_installed",
                reason=(
                    f"{plugin}: not installed; {len(holders)} entit{'y' if len(holders) == 1 else 'ies'} keep its fields "
                    f"({', '.join(sorted(fields))}), hidden from a plain read and not writable until it is installed again"
                ),
                severity=self._validation.severity_for("plugin_not_installed", "plugin"),
            )
            for plugin, (fields, holders) in sorted(kept.items())
        ]
