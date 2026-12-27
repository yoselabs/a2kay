"""What :class:`~a2kay.routers.graph.GraphRouter`'s ``validate_vault`` and ``doctor`` check: the vault's links and
every file on disk, as the report rows the verbs return. Each runs in a worker thread, called by the verb."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.core import lock_drift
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


class GraphChecks:
    """The vault checks behind ``validate_vault`` and ``doctor``."""

    # Set by GraphRouter.__init__ (declared here for the mixin's type checks).
    _graph: GraphReads
    _validation: ValidationService
    _vault: Path
    _jobs_dir: Path | None
    _budget_status: Callable[[], list[BudgetStatus]]

    def _broken_row(self, edge: Edge) -> BrokenRefRow:
        """A broken link as the report shows it: `ambiguous` with its candidates when several entities answer to the text."""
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
        # An id written twice (ADR 0036): the name carries it, so a frontmatter copy is
        # flagged for removal, agreeing or not. The name wins (ADR 0032).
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
        # A file that declares a kind but whose name fits none of that kind's patterns
        # is not an entity at all (ADR 0036). Without this it drops out silently.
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
        # Declared-``type:``↔path-inferred type disagreements (okf-type-rename): the
        # path is authoritative, so a disagreeing frontmatter ``type`` is flagged for
        # cleanup (path wins). Absent ``type:`` is never a mismatch.
        for node, fm_type, path_type in type_mismatches(self._graph.all_nodes(visibility=FULL), self._validation.schemas()):
            finding_rows.append(
                SchemaFindingRow(
                    type=path_type,
                    check="type_mismatch",
                    reason=f"{node.uri}: frontmatter_type={fm_type} path_type={path_type} (path wins)",
                    severity=self._validation.severity_for("type_mismatch", node.type),
                ),
            )
        # A fact past its `expires` date (ontology-v2 D4): reported, never rewritten —
        # the stored status stays what the author last said.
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
        # A link field naming no entity yet (a2kay-p0h0.70): kept on purpose, so a warning,
        # not a broken ref; listed so a name that never binds does not wait unseen.
        finding_rows.extend(
            SchemaFindingRow(
                type=parse_uri(e.source_uri).type,
                check="waiting_link",
                reason=f"{e.source_uri.removeprefix('kay://entity/')}: {e.edge_type} names {e.text!r}, which is no entity yet",
                severity=self._validation.severity_for("waiting_link", parse_uri(e.source_uri).type),
            )
            for e in self._graph.waiting_refs()
        )
        # A job that declares a kind this vault does not register never runs (ADR 0037).
        # `info`: the vault is valid; the job is waiting for a kind someone may add.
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
        names = EntityNames(read, schemas, folders, self._vault)  # the label rule reads the files walked, as a write reads the store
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
        rows.extend(budget_findings(self._budget_status()))
        # The cross-entity content rules (content-homes D3, ADR 0052): over the same entities.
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
        """The installed dists that differ from ``uv.lock``: the startup log's check (a2kay-spf5), reported by the doctor too.

        ``$A2KAY_LOCK_FILE`` names another lock, for a check made elsewhere than in a checkout.
        """
        named = os.environ.get("A2KAY_LOCK_FILE")
        drift = lock_drift.check(Path(named) if named else lock_drift.find_lock())
        return [f"{m.name}: installed {m.installed}, uv.lock pins {' or '.join(m.locked)}" for m in drift.mismatches]

    def _removed_plugin_notes(self, entities: Sequence[Entity]) -> list[SchemaFindingRow]:
        """One note per plugin that is gone but whose prefixed fields entities still hold (ADR 0042 item 11).

        The fields are kept as written, hidden from a plain read and refused as writes; the note says
        so once, however many entities hold them, and that reinstalling the plugin brings them back.
        """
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
