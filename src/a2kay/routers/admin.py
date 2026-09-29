"""AdminRouter — operational verbs, CLI-only (ADR 0011/0022).

These are not part of the agent-facing MCP surface; they are the operator's
maintenance kit. ``surfaces=("cli",)`` mounts a verb on the CLI only — off the
MCP agent surface AND off the HTTP API.
Covers health, reindex, reconcile, audit-log readback, profile kernel get/set,
instance info, and a plain-folder vault export (the S5 "exit cost = stop the
daemon" defense).
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core.events import ChangeEventBus, ChangeOp, publish_change
from a2kay.core.typed_errors import ValidationError
from a2kay.core.uri import ref as entity_ref
from a2kay.core.write_scope import WriteScope
from a2kay.routers import _base as verb
from a2kay.services import link_names
from a2kay.services import sync as sync_svc
from a2kay.services.audit_middleware import audited
from a2kay.services.evidence_proposals import EvidenceProposalStore
from a2kay.services.feedback_store import FeedbackStore
from a2kay.services.files.export import copy_vault
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.history import GitHistory, History, recover_at_boot
from a2kay.services.history_push import history_report, pending_paths, pusher_for, rebase_onto_upstream
from a2kay.services.indexes import IndexSet
from a2kay.services.jobs import discover as discover_jobs
from a2kay.services.jobs import run_job as run_job_svc
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import missing_kinds
from a2kay.services.jobs.trust import TrustStore
from a2kay.services.reconciler import reconcile as run_reconcile
from a2kay.services.validation import GateViolation, ValidationService
from a2kay.wire.models import (
    BaselineResult,
    DismissResult,
    ExportResult,
    HealthResult,
    HistoryReport,
    HistoryResolveResult,
    HistoryStatusResult,
    InstanceInfo,
    JobRunReport,
    JobStatusReport,
    JobSummary,
    PrecommitHookResult,
    ProfileResult,
    ProfileSetResult,
    ReconcileResult,
    ReindexResult,
    ResyncNamesResult,
    SyncResult,
    TrustResult,
)

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.services.audit_store import AuditStore
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.index import SearchStore

#: The identity kernel: the one `profile` entity (ADR 0016, ADR 0037).
_KERNEL = entity_ref("profile", "me")

# Operator verbs: CLI-only. `surfaces=("cli",)` is the operator surface — off the
# MCP (claude.ai agent) surface AND off the HTTP API.
_CLI: tuple[str, ...] = ("cli",)

log = logging.getLogger(__name__)


def _parse_since(since: str | None) -> datetime | None:
    """``since`` off the wire as a datetime, or a typed input error.

    ``datetime.fromisoformat`` raises a bare ``ValueError``, which reaches the caller as
    ``kind="bug"`` — a 500 for a mistyped timestamp. This is caller input, so it is an
    input error, and the message says what shape was wanted.

    Deliberately NOT the lenient parse ``feedback_store._parse_ts`` does. That one reads
    a timestamp out of a FILE and floors an unreadable one to ``datetime.min``, because a
    reader over stored data must stay total — one bad file must not hide the rest. A
    filter argument has no such duty: silently widening it to "everything" would answer a
    question the caller did not ask.
    """
    if not since:
        return None
    try:
        return datetime.fromisoformat(since)
    except ValueError as exc:
        msg = f"bad_since: {since!r} is not an ISO 8601 timestamp (e.g. 2026-09-24 or 2026-09-24T10:00:00Z)"
        raise ValidationError(msg, details={"reason": "bad_since", "since": since}) from exc


class AdminRouter(verb.Router):
    slug = "admin"

    def __init__(
        self,
        *,
        layout: VaultLayout,
        ontology: OntologyStore,
        graph: GraphStore,
        audit: AuditStore | None = None,
        search: SearchStore | None = None,
        events: ChangeEventBus | None = None,
        write_scope: WriteScope | None = None,
        history: History | None = None,
        validation: ValidationService | None = None,
        store: EntityStore | None = None,
        proposals: EvidenceProposalStore | None = None,
        feedback: FeedbackStore | None = None,
    ) -> None:
        super().__init__()
        self._layout = layout
        self._ontology = ontology
        self._graph = graph
        # Evidence proposals keep their own table in the graph file (evidence-verification
        # D1); the store over it is built by `app` and passed in (architecture review 4).
        self._proposals = proposals or EvidenceProposalStore(graph.connection())
        self._audit_store = audit
        # The one feedback store, built by `app`; only this readback when unwired.
        self._feedback = feedback or FeedbackStore(layout=layout)
        self._search = search
        self._indexes = IndexSet.of(layout.vault_root, ontology, graph, search)
        # The single ValidationService instance (ADR 0006/0008). The sync-gate
        # (two-gate-validation D-1) is built from it in ``synchronize``; the
        # baseline-seed verb (D-3) reuses it to compute current block violations.
        # Optional so unit tests that don't exercise the gate can omit it (the gate
        # is simply not injected, and sync proceeds ungated — save-time validation
        # still guards the mediated path).
        self._validation = validation
        # The shared write scope (server-owned-history D1). Default-construct a private
        # one when unwired (unit tests) — still serializes within the call.
        self._write_scope = write_scope or WriteScope()
        # The vault's history, for the operator's history verbs (server-owned-history D12).
        self._history: History = history or GitHistory(layout.vault_root)
        # Shared post-commit change bus (change-events): reconcile publishes a
        # ChangeEvent per out-of-band divergence so the in-serve dispatcher fires
        # triggers (a2kay-reactive-reconcile). No bus (CLI / unit) → publish is a
        # no-op, so a standalone CLI reconcile fires nothing.
        self._events = events
        # The entity store, for the admin verbs that change an entity (`profile_set`,
        # `resync_link_names`): the same single-writer scope, validation and reindex as
        # every entity write (a2kay-foc). The store, not `EntityRouter`: `@audited` has no
        # notion of nesting, so a nested `entity.update` would log the profile body the
        # audit-log spec forbids `profile_set` to log.
        self._store: EntityStore = store or VaultEntityStore(
            vault_root=layout.vault_root,
            ontology=ontology,
            validation=validation or ValidationService(schemas=ontology, ref_resolver=graph),
            graph=graph,
            instance=layout.instance,
            search=search,
            write_scope=self._write_scope,
        )

    @verb.read(surfaces=_CLI)
    @audited("admin.health")
    async def health(self) -> HealthResult:
        vault = self._layout.vault_root
        return HealthResult(
            vault_writable=vault.exists() and _writable(vault),
            dot_a2kay_present=self._layout.dot_a2kay.exists(),
            graph_db_present=self._layout.graph_db.exists(),
            config_readable=self._layout.derived_root.exists(),
            types_registered=len(self._ontology.schemas),
            # An operator command: the full probe, push access included.
            history=history_report(vault, self._layout.history_status_path, check_push=True),
        )

    @verb.read(surfaces=_CLI)
    @audited("admin.history_status")
    async def history_status(self) -> HistoryStatusResult:
        """History's state, its alerts, and what is not committed yet, by why (CLI-only)."""
        vault = self._layout.vault_root
        return HistoryStatusResult(
            history=history_report(vault, self._layout.history_status_path),
            pending=pending_paths(vault),
        )

    @verb.write(surfaces=_CLI)
    @audited("admin.history_push")
    async def history_push(self) -> HistoryReport:
        """Push the vault's history now, once (CLI-only). Clears a refused-credentials stop."""
        await asyncio.to_thread(pusher_for(self._layout, health=self._history.health).push_now)
        return history_report(self._layout.vault_root, self._layout.history_status_path)

    @verb.write(surfaces=_CLI)
    @audited("admin.history_resolve")
    async def history_resolve(self) -> HistoryResolveResult:
        """Put this vault's history back on top of its remote (CLI-only; the server must be stopped).

        Commits what is left dirty, rebases the branch onto its upstream, re-indexes what
        arrived and pushes. On a conflict it stops with the rebase in progress and names
        the files; fix them in an editor, ``git rebase --continue``, and run this again.
        """
        await recover_at_boot(self._write_scope, self._history)
        result = await asyncio.to_thread(rebase_onto_upstream, self._layout.vault_root)
        if result.state != "ok":
            return result
        await self.reconcile()
        status = await asyncio.to_thread(pusher_for(self._layout, health=self._history.health).push_now)
        return result.model_copy(update={"pushed": status.state == "ok"})

    @verb.read(surfaces=_CLI)
    @audited("admin.instance_info")
    async def instance_info(self) -> InstanceInfo:
        return InstanceInfo(
            instance=self._layout.instance,
            vault_root=str(self._layout.vault_root),
            derived_root=str(self._layout.derived_root),
            node_count=len(self._graph.all_nodes()),
            types=self._ontology.names(),
        )

    @verb.write(surfaces=_CLI)
    @audited("admin.reindex")
    async def reindex(self) -> ReindexResult:
        before = len(self._graph.all_nodes())
        # Every derived model, rebuilt in one pass (ADR 0023). Graph and search stay
        # consistent because one call reaches both, not because two calls happen to
        # sit next to each other here.
        self._indexes.rebuild()
        # A full rebuild re-derives everything, so the counts ARE the totals: it
        # upserted every node it now holds and every edge it now holds.
        after = len(self._graph.all_nodes())
        return ReindexResult(
            nodes_before=before,
            nodes_after=after,
            nodes_upserted=after,
            edges_upserted=self._graph.edge_count(),
            pending_edges=len(self._graph.pending_edges()),
        )

    @verb.write(surfaces=_CLI)
    @audited("admin.reconcile")
    async def reconcile(self) -> ReconcileResult:
        # CLI-only on the MCP surface (lean-mcp-surface): agents call `sync`, which
        # reconciles internally. `surfaces=_CLI` gates only MCP-client exposure, not
        # in-process/spoke calls, so a running server still reconciles in-process and
        # divergence events reach the in-serve trigger dispatcher
        # (a2kay-reactive-reconcile). A standalone CLI reconcile has no dispatcher, so
        # its events fire nothing.
        def emit(type_: str, id_: str, _uri: str, op: ChangeOp) -> None:
            publish_change(self._events, entity_ref(type_, id_), op, instance=self._layout.instance)

        report = run_reconcile(self._layout.vault_root, self._ontology.schemas, self._graph, self._indexes, on_change=emit)
        return ReconcileResult(
            created=report.created,
            modified=report.modified,
            deleted=report.deleted,
            orphan=report.orphan,
            summary=report.summary,
        )

    @verb.write(canonical_name_override="sync")
    @audited("admin.synchronize")
    async def synchronize(self, *, message: str | None = None, dry_run: bool = False) -> SyncResult:
        """Synchronize the vault with its git remote: commit, pull, reconcile, push.

        The one deliberate sync action (a2kay-sync). On a merge conflict it raises
        a typed error carrying each conflicted node's clean ours/theirs versions;
        resolve those with ``entity.update`` and call again to resume. Pass
        ``dry_run=True`` to preview what would be committed without mutating, and
        an optional ``message`` for the commit. Gated by ``A2KAY_SYNC_MODE``
        (off / pull-only / full).
        """
        # Sync-gate (two-gate-validation D-1): a callback over the injected
        # ValidationService. sync.py never imports it — the router closes over the
        # service + vault root here. Unwired (no validation) → no gate.
        gate = None
        if self._validation is not None:
            validation = self._validation
            vault_root = self._layout.vault_root

            def gate(paths: list[str]) -> list[GateViolation]:
                return validation.gate(paths, vault_root=vault_root)

        return await sync_svc.synchronize(
            self._layout.vault_root,
            mode=sync_svc.current_mode(),
            schemas=self._ontology.schemas,
            graph=self._graph,
            reconcile=self.reconcile,
            write_guard=self._write_scope.guard,
            gate=gate,
            message=message,
            dry_run=dry_run,
        )

    @verb.write(surfaces=_CLI)
    @audited("admin.baseline_validation")
    async def baseline_validation(self) -> BaselineResult:
        """Seed / re-tighten the ratchet baseline (two-gate-validation D-3, CLI-only).

        Scans the whole vault, computes every current block-severity violation, and
        OVERWRITES ``.a2kay/validation-baseline.yml`` with the full ``path -> checks``
        map. Run once to accept a messy vault, and again after a cleanup to drop
        entries that no longer apply. An operator act, never an agent act.
        """
        vault = self._layout.vault_root
        baseline_path = self._layout.validation_baseline
        mapping: dict[str, list[str]] = {}
        if self._validation is not None:
            async with self._write_scope():
                mapping = self._validation.seed_baseline(vault, baseline_path)
                WriteScope.touched(str(baseline_path))
        return BaselineResult(
            path=str(baseline_path.relative_to(vault)) if baseline_path.is_relative_to(vault) else str(baseline_path),
            nodes=len(mapping),
            checks=sum(len(v) for v in mapping.values()),
        )

    @verb.write(surfaces=_CLI)
    @audited("admin.install_precommit_hook")
    async def install_precommit_hook(self) -> PrecommitHookResult:
        """Install a ``.git/hooks/pre-commit`` gate (two-gate-validation D-4, CLI-only).

        Writes an executable POSIX-sh hook that runs the a2kay gate over the staged
        files and exits non-zero on a new block-severity violation, so a ``git commit``
        outside ``synchronize`` is also caught locally. This is the ONLY verb that
        writes into ``.git/``; a2kay never touches it implicitly.
        """
        sync_svc.install_precommit_hook(self._layout.vault_root)
        return PrecommitHookResult(path=".git/hooks/pre-commit", installed=True)

    @verb.list_("ts", "verb", "principal", "result", "latency_ms", surfaces=_CLI)
    @audited("admin.audit_log")
    async def audit_log(
        self,
        *,
        verb: str | None = None,
        principal: str | None = None,
        result_prefix: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        if self._audit_store is None:
            return []
        entries = self._audit_store.query(verb=verb, principal=principal, result_prefix=result_prefix, limit=limit)
        return [
            {
                "ts": e.ts.isoformat(),
                "verb": e.verb,
                "principal": e.principal,
                "result": e.result,
                "latency_ms": e.latency_ms,
            }
            for e in entries
        ]

    @verb.list_("ts", "kind", "source_tool", "situation", "path", surfaces=_CLI)
    @audited("admin.feedback_list")
    async def feedback_list(
        self,
        *,
        kind: str | None = None,
        source_tool: str | None = None,
        since: str | None = None,
    ) -> list[dict[str, Any]]:
        """List friction reports from `.a2kay/feedback/`, most-recent first (retrieval rung 1).

        Operator/dev readback of the feedback loop — CLI-only, off the agent MCP
        surface (agents *write* feedback, they don't consume it here). Read-only;
        never mutates. Filter by `kind`, `source_tool`, and an ISO `since` timestamp.
        """
        since_dt = _parse_since(since)
        return [
            {
                "ts": r.ts,
                "kind": r.kind,
                "source_tool": r.source_tool,
                "situation": r.situation,
                "path": r.path,
            }
            for r in self._feedback.list(kind=kind, source_tool=source_tool, since=since_dt)
        ]

    @verb.read(surfaces=_CLI)
    @audited("admin.profile_get")
    async def profile_get(self) -> ProfileResult:
        kernel = self._store.get(_KERNEL)
        return ProfileResult(frontmatter=dict(kernel.frontmatter), body=kernel.body)

    @verb.write(surfaces=_CLI)
    @audited("admin.profile_set", redact=("body",))
    async def profile_set(self, *, body: str, frontmatter: dict[str, Any] | None = None) -> ProfileSetResult:
        """Write the identity kernel — an entity write like any other (a2kay-foc).

        `profile` is a core kind (ADR 0037), so the kernel is always an entity: the write
        takes the store's lock, is validated and reindexed, and publishes
        `profile.created`/`profile.updated`, which is what `profile-regen` listens for.
        A body and frontmatter identical to what is there change nothing and say so.
        """
        fields = frontmatter or {}
        async with self._store.write():
            if self._store.exists(_KERNEL):
                saved = self._store.save(_KERNEL, set=fields, body=body)
                entity, op, changed = saved.entity, "updated", saved.changed
            else:
                entity, op, changed = self._store.create("profile", id_=_KERNEL.id, set=fields, body=body).entity, "created", True
        if changed:
            publish_change(self._events, _KERNEL, op, instance=self._layout.instance)
        return ProfileSetResult(path=entity.path or "", written=changed)

    @verb.write(surfaces=_CLI)
    @audited("admin.export_vault")
    async def export_vault(self, *, dest: str) -> ExportResult:
        """Copy the vault to a plain-folder snapshot (exit-cost defense, S5; see ``files.export``)."""
        target = Path(dest) if "/" in dest else self._layout.vault_root.parent / dest
        count = copy_vault(self._layout, target)
        return ExportResult(dest=str(target), files_copied=count)

    @verb.write(surfaces=_CLI)
    @audited("admin.resync_link_names")
    async def resync_link_names(self) -> ResyncNamesResult:
        """Re-sync stale display names in ``[[anchor|name]]`` wikilinks (ADR 0030 D-4).

        For each link that carries a display name, if the resolved target's current
        title differs from that name, rewrite the display text to the title — the
        ``anchor`` and link integrity are never touched. A stale display name is not
        a broken link, so this is maintenance (CLI-only), never on the write path.
        Idempotent: a second run over already-synced names updates nothing.
        """
        out = await link_names.resync_link_names(self._store, self._graph, self._ontology.schemas, self._layout.vault_root)
        for ref in out.changed:
            publish_change(self._events, ref, "updated", instance=self._layout.instance)
        return ResyncNamesResult(links_updated=out.links_updated, files_changed=len(out.changed), skipped_non_entity=out.skipped_non_entity)

    # --- jobs (ADR 0018, CLI-only) ---------------------------------------

    @verb.list_("name", "valid", "schedule", "needs", "missing_kinds", surfaces=_CLI)
    @audited("admin.list_jobs")
    async def list_jobs(self) -> list[JobSummary]:
        """List jobs in `.a2kay/jobs/` (metadata via AST — never executes them)."""
        out: list[JobSummary] = []
        for rec in discover_jobs(self._layout.jobs_dir):
            m = rec.meta
            out.append(
                JobSummary(
                    name=m.name if m else rec.path.stem,
                    valid=rec.valid,
                    reason=rec.reason,
                    schedule=m.schedule if m else None,
                    triggers=list(m.triggers) if m else [],
                    needs=list(m.needs) if m else [],
                    missing_kinds=list(missing_kinds(m, self._ontology.names())) if m else [],
                    llm_model=m.llm_model if m else None,
                    timeout_seconds=m.timeout_seconds if m else 300,
                )
            )
        return out

    @verb.write(surfaces=_CLI)
    @audited("admin.run_job")
    async def run_job(self, *, name: str, args: dict[str, Any] | None = None) -> JobRunReport:
        """Run a trusted job by name (refused if the vault is untrusted).

        ``args`` is an optional JSON object handed to the job over stdin (a job
        must declare ``run(ctx, args)`` to receive it); it is validated + size-
        capped by the service before the subprocess is spawned. CLI-only (D-4).
        """
        r = run_job_svc(self._layout, name, args=args, registered=self._ontology.names())
        return JobRunReport(name=r.name, status=r.status, duration_ms=r.duration_ms, result=r.result, error=r.error)

    @verb.read(surfaces=_CLI)
    @audited("admin.job_status")
    async def job_status(self, *, name: str) -> JobStatusReport:
        # Run history is its own single-writer sidecar, never a build_components
        # store (the DirectCtx job subprocess re-opens those, and runs.duckdb must
        # not be in that set). Open it transiently to read the last outcome.
        with RunHistoryStore.open(self._layout.runs_db) as history:
            row = history.last(name)
        if row is None:
            return JobStatusReport(name=name, found=False)
        return JobStatusReport(
            name=row.name, found=True, status=row.status, duration_ms=row.duration_ms, result=row.result, error=row.error
        )

    @verb.list_("statement_uri", "statement", "evidence_uri", "score", "reason", surfaces=_CLI)
    @audited("admin.list_evidence_proposals")
    async def list_evidence_proposals(self, *, limit: int | None = None) -> list[dict[str, Any]]:
        """List proposed evidence links awaiting a decision, strongest first (evidence-verification).

        Operator readback of the matcher's queue — CLI-only, off the agent MCP
        surface, which stays frozen at thirteen tools. Read-only. Accepting a
        proposal is not a verb here: append the evidence ref to the statement with
        ``entity.update`` and the derived ``basis`` follows (design D5).
        """
        return [
            {
                "statement_uri": p.statement_uri,
                "statement": p.statement_content,
                "subject_uri": p.subject_uri,
                "evidence_uri": p.evidence_uri,
                "score": p.score,
                "reason": p.reason,
                "created_at": p.created_at,
            }
            for p in self._proposals.pending(limit=limit)
        ]

    @verb.write(surfaces=_CLI)
    @audited("admin.dismiss_evidence_proposal")
    async def dismiss_evidence_proposal(self, *, statement_uri: str, evidence_uri: str) -> DismissResult:
        """Reject a proposed evidence link so it is never offered again.

        The row is kept, not deleted: persisting the rejection is what stops the
        next sweep from re-proposing the same pair forever.
        """
        changed = self._proposals.dismiss(statement_uri=statement_uri, evidence_uri=evidence_uri)
        return DismissResult(statement_uri=statement_uri, evidence_uri=evidence_uri, dismissed=changed)

    @verb.write(surfaces=_CLI)
    @audited("admin.trust_vault")
    async def trust_vault(self) -> TrustResult:
        """Trust this vault's jobs on this machine (recorded outside the vault)."""
        store = TrustStore(self._layout.trust_path)
        store.grant(self._layout.vault_root, self._layout.jobs_dir)
        return TrustResult(vault=str(self._layout.vault_root), trusted=True)

    @verb.write(surfaces=_CLI)
    @audited("admin.untrust_vault")
    async def untrust_vault(self) -> TrustResult:
        store = TrustStore(self._layout.trust_path)
        store.revoke(self._layout.vault_root)
        return TrustResult(vault=str(self._layout.vault_root), trusted=False)

    tools = (
        health,
        history_status,
        history_push,
        history_resolve,
        instance_info,
        reindex,
        reconcile,
        synchronize,
        baseline_validation,
        install_precommit_hook,
        audit_log,
        feedback_list,
        profile_get,
        profile_set,
        export_vault,
        resync_link_names,
        list_jobs,
        run_job,
        job_status,
        list_evidence_proposals,
        dismiss_evidence_proposal,
        trust_vault,
        untrust_vault,
    )


def _writable(path: Path) -> bool:
    return os.access(path, os.W_OK)


__all__ = ["AdminRouter"]
