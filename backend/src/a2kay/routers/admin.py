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
import functools
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import git_porcelain as git

from a2kay.core.attachments import attachments_dir
from a2kay.core.events import ChangeEventBus, ChangeOp, publish_change
from a2kay.core.read_only import SYNC_PRINCIPAL
from a2kay.core.sensitivity import FULL
from a2kay.core.typed_errors import A2KayError, InvalidArgumentError
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import parse_anchor
from a2kay.core.uri import ref as entity_ref
from a2kay.core.vault_format import VAULT_FORMAT, read_format
from a2kay.core.write_scope import WriteScope
from a2kay.routers import _base as verb
from a2kay.routers._entity_helpers import frontmatter_out
from a2kay.services import addressing, duplicates
from a2kay.services.audit.feedback_store import FeedbackStore
from a2kay.services.audit.middleware import audited
from a2kay.services.files import verify as attachment_verify
from a2kay.services.files.export import copy_vault
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.history.commits import GitHistory, History
from a2kay.services.history.sync import history_report, history_sync_for, pending_paths
from a2kay.services.indexes import IndexSet
from a2kay.services.jobs import run_job as run_job_svc
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import discover_all as discover_jobs
from a2kay.services.jobs.manifest import missing_kinds
from a2kay.services.jobs.protocol import MAX_MODEL_CALLS_ENV
from a2kay.services.jobs.runner import resolve_trusted_record
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.trust import TrustStore
from a2kay.services.links import names as link_names
from a2kay.services.reconciler import reconcile as run_reconcile
from a2kay.services.search.warm import embed_batch
from a2kay.services.validation import ValidationService
from a2kay.wire.models import (
    AttachmentVerifyReport,
    BaselineResult,
    DuplicateReport,
    ExportResult,
    HealthResult,
    HistoryReport,
    HistoryStatusResult,
    HistorySyncResult,
    InstanceInfo,
    JobRunReport,
    JobStatusReport,
    JobSummary,
    LocateResult,
    ProfileResult,
    ProfileSetResult,
    ReconcileResult,
    ReindexResult,
    ResyncNamesResult,
    TrustResult,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from contextlib import AbstractAsyncContextManager

    from a2kay.core.layout import VaultLayout
    from a2kay.core.leases import LeaseRegistry
    from a2kay.routers.entity import EntityRouter
    from a2kay.services.audit.store import AuditStore
    from a2kay.services.entity.store import EntityStore
    from a2kay.services.graph.store import GraphStore
    from a2kay.services.history.sync import HistorySync
    from a2kay.services.jobs.runner import JobRunResult
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.index import SearchStore

#: The identity kernel: the one `profile` entity (ADR 0037).
_KERNEL = entity_ref("profile", "me")

# Operator verbs: CLI-only. `surfaces=("cli",)` is the operator surface — off the
# MCP (claude.ai agent) surface AND off the HTTP API.
_CLI: tuple[verb.Surface, ...] = ("cli",)
# The owner's web UI (ADR 0078) reads the instance's own state: CLI and the internal `api` surface, never MCP.
_CLI_API: tuple[verb.Surface, ...] = ("cli", "api")

log = logging.getLogger(__name__)


def _parse_instant(value: str | None, *, argument: str = "since") -> datetime | None:
    """An instant off the wire (``since``, ``until``) as an aware datetime, or a typed input error.

    ``datetime.fromisoformat`` raises a bare ``ValueError``, which reaches the caller as
    ``kind="bug"`` — a 500 for a mistyped timestamp. This is caller input, so it is an
    input error, and the message says what shape was wanted. A naive value is UTC: the
    records it is compared with are aware, and naive against aware raises ``TypeError``.

    Deliberately NOT the lenient parse ``audit.feedback_store._parse_ts`` does. That one reads
    a timestamp out of a FILE and floors an unreadable one to ``datetime.min``, because a
    reader over stored data must stay total — one bad file must not hide the rest. A
    filter argument has no such duty: silently widening it to "everything" would answer a
    question the caller did not ask.
    """
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        msg = f"bad_{argument}: {value!r} is not an ISO 8601 timestamp (e.g. 2026-09-24 or 2026-09-24T10:00:00Z)"
        raise InvalidArgumentError(msg, details={"argument": argument, "value": value}) from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class AdminRouter(verb.Router):
    """The owner's maintenance: history and sync, jobs and trust, indexes, the audit log, export."""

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
        feedback: FeedbackStore | None = None,
        leases: LeaseRegistry | None = None,
    ) -> None:
        super().__init__()
        self._layout = layout
        #: The entity verbs the check after a merge deletes copies and files asks with; set by `app`, which builds both.
        self.entities: EntityRouter | None = None
        # The leases a job run by hand is minted under, checked by the spoke it calls.
        self._leases = leases
        #: Where a job run by hand reaches this process's stores: a context yielding the
        #: internal spoke's URL for the run. Set by the entrypoint that owns them (serve binds
        #: its spoke, the CLI opens one for the run), since a child that opens them itself
        #: meets the owner lock (a2kay-1tga). Unset, the job opens the stores itself, which
        #: only works where no owner lock is held.
        self.job_spoke: Callable[[], AbstractAsyncContextManager[str]] | None = None
        self._ontology = ontology
        self._graph = graph
        self._audit_store = audit
        # The one feedback store, built by `app`; only this readback when unwired.
        self._feedback = feedback or FeedbackStore(layout=layout)
        self._search = search
        self._indexes = IndexSet.of(layout.vault_root, ontology, graph, search)
        # The single ValidationService instance (ADR 0006/0008). The baseline-seed verb
        # (two-gate-validation D-3) uses it to compute current block violations. Optional
        # so unit tests that don't seed a baseline can omit it.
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

    @verb.read(name="admin_health", cache=False, surfaces=_CLI_API)
    @audited("admin.health")
    async def health(self) -> HealthResult:
        """Check this instance: the vault is writable, its stores exist, kinds are registered, and history
        can commit and push (push access is probed).
        """
        vault = self._layout.vault_root
        return HealthResult(
            vault_writable=vault.exists() and _writable(vault),
            dot_a2kay_present=self._layout.dot_a2kay.exists(),
            graph_db_present=self._layout.graph_db.exists(),
            config_readable=self._layout.derived_root.exists(),
            types_registered=len(self._ontology.schemas),
            # An operator command: the full probe, push access included.
            history=history_report(vault, self._layout.history_status_path, check_push=True),
            vault_format=read_format(vault),
            code_format=VAULT_FORMAT,
        )

    @verb.read(name="admin_history_status", cache=False, surfaces=_CLI_API)
    @audited("admin.history_status")
    async def history_status(self) -> HistoryStatusResult:
        """History's state, its alerts, and what is not committed yet, by why (CLI-only)."""
        vault = self._layout.vault_root
        return HistoryStatusResult(
            history=history_report(vault, self._layout.history_status_path),
            pending=pending_paths(vault),
        )

    @verb.write(name="admin_history_push", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.history_push")
    async def history_push(self) -> HistoryReport:
        """Push the vault's history now, once (CLI-only). Clears a refused-credentials stop."""
        await asyncio.to_thread(self.history_sync.push_now)
        return history_report(self._layout.vault_root, self._layout.history_status_path)

    @verb.write(name="admin_sync", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.sync")
    async def sync(self) -> HistorySyncResult:
        """Sync the vault with its remote now: fetch, merge, re-index, push (CLI-only; also `a2kay sync`).

        After a merge conflict, resolve the markers in the named files in the vault folder
        and run this again: it finishes the merge and unlocks the knowledge base.
        """
        return await self.history_sync.sync()

    @verb.write(name="admin_verify_attachments", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.verify_attachments")
    async def verify_attachments(self, *, backfill: bool = False) -> AttachmentVerifyReport:
        """Check every attachment's bytes against its manifest entry (CLI-only).

        Reports `missing`, `mismatch` (an unfetched LFS pointer too), `unhashed`,
        `binary_as_text` and `unrecorded` files, and the bytes held in git LFS. Writes
        nothing unless `backfill`, which records the hash of every `unhashed` entry whose
        bytes are present, a commit per slice of the write lock.

        Reads only the entities that hold attachments (a few seconds at 20,000 entities); agent writes go on meanwhile.
        """
        vault = self._layout.vault_root
        found = await asyncio.to_thread(attachment_verify.check, vault, self._ontology.schemas)
        backfilled = 0
        if backfill and found.unhashed:
            backfilled = await attachment_verify.backfill_hashes(self._store, vault, self._ontology.schemas, found.unhashed)
            found.problems = [p for p in found.problems if p.verdict != "unhashed"]
        return AttachmentVerifyReport(ok=found.ok + backfilled, problems=found.problems, lfs_bytes=found.lfs_bytes, backfilled=backfilled)

    @functools.cached_property
    def history_sync(self) -> HistorySync:
        """The one sync with the remote for this vault: the server's sync service runs it, and
        `sync`/`history_push` called through the server act on the same state (a cleared
        refused-credentials stop is cleared for the service too)."""
        return history_sync_for(
            self._layout,
            scope=self._write_scope,
            history=self._history,
            reindex=self.reconcile,
            after_merge=self.check_duplicates,
        )

    @verb.write(name="admin_check_duplicates", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.check_duplicates")
    async def check_duplicates(self) -> DuplicateReport:
        """Settle duplicate entities now (ADR 0090); a merge runs it before the push. An exact copy of another entity is
        deleted, its links moved to the copy the remote holds (else the lower uri); entities of one kind sharing a
        title under one parent, which differ, get one ask each naming them. Changes nothing when there are none.
        """
        report = DuplicateReport()
        entities = self.entities
        if entities is None:
            return report
        vault = self._layout.vault_root
        upstream = await asyncio.to_thread(git.upstream, vault, ambient=os.environ)

        def published(rel: str) -> bool:
            return upstream is not None and git.show_at(vault, rel, upstream, ambient=os.environ) is not None

        for group in duplicates.exact_groups(self._graph):
            kept = duplicates.survivor(group, published)
            for node in group:
                if node.uri == kept.uri:
                    continue
                dropped, stays = addressing.ref_of(node.uri), addressing.ref_of(kept.uri)
                try:
                    await entities.delete(ref=dropped, replace_with=stays)
                except A2KayError as exc:
                    report.refused.append(f"{dropped}: {exc}")
                else:
                    report.collapsed.append(f"{dropped} -> {stays}")
        for twins in duplicates.twin_groups(self._graph):
            refs = [addressing.ref_of(n.uri) for n in twins]
            title = f"{len(refs)} {twins[0].type} entities are titled {twins[0].title!r}: are they one?"[:300]
            body = (
                f"{', '.join(refs)} share a title under one parent but differ. If they are one thing, keep one: update it "
                "with what the other holds, then delete the other with `replace_with` so its links move.\n"
            )
            try:
                made = await entities.create(
                    type_="ask",
                    title=title,
                    fields={"asked_by": "a2kay:duplicates", "options": ["keep both", "merge into one"], "about": refs},
                    body=body,
                )
            except A2KayError:
                continue  # the same question is already asked
            report.asked.append(made.ref)
        return report

    @verb.read(name="admin_instance_info", cache=False, surfaces=_CLI_API)
    @audited("admin.instance_info")
    async def instance_info(self) -> InstanceInfo:
        """Name this instance: its vault folder, its derived-data folder, its node count and its kinds."""
        return InstanceInfo(
            instance=self._layout.instance,
            vault_root=str(self._layout.vault_root),
            derived_root=str(self._layout.derived_root),
            node_count=len(self._graph.all_nodes(visibility=FULL)),
            types=self._ontology.names(),
        )

    @verb.write(name="admin_reindex", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.reindex")
    async def reindex(self) -> ReindexResult:
        """Rebuild every derived index (graph and search) from the vault files, in one pass.

        Slow on a large vault (minutes at 20,000 entities) but not blocking: agent writes go on while it runs.
        """
        before = len(self._graph.all_nodes(visibility=FULL))
        # Every derived model, rebuilt in one pass (ADR 0023). Graph and search stay
        # consistent because one call reaches both, not because two calls happen to
        # sit next to each other here. The pass is slices of the write guard, so agent writes
        # go on between them; the embeddings follow, as the warm service fills them.
        await self._indexes.rebuild(self._write_scope.guard)
        if self._search is not None:
            while await embed_batch(self._search, self._write_scope):
                pass
        # A full rebuild re-derives everything, so the counts ARE the totals: it
        # upserted every node it now holds and every edge it now holds.
        after = len(self._graph.all_nodes(visibility=FULL))
        return ReindexResult(
            nodes_before=before,
            nodes_after=after,
            nodes_upserted=after,
            edges_upserted=self._graph.edge_count(),
            pending_edges=len(self._graph.pending_edges()),
        )

    @verb.write(name="admin_reconcile", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.reconcile")
    async def reconcile(self) -> ReconcileResult:
        """Bring the indexes in line with files changed outside a2kay: report what was created, modified or
        deleted. A running server does this by itself (`sync`).
        """
        # CLI-only on the MCP surface (lean-mcp-surface): agents call `sync`, which
        # reconciles internally. `surfaces=_CLI` gates only MCP-client exposure, not
        # in-process/spoke calls, so a running server still reconciles in-process and
        # divergence events reach the in-serve trigger dispatcher
        # (a2kay-reactive-reconcile). A standalone CLI reconcile has no dispatcher, so
        # its events fire nothing.
        async with self._write_scope(principal=SYNC_PRINCIPAL):  # index repair, allowed on a read-only server like the watcher
            return self._reconcile(None)

    async def reconcile_paths(self, paths: Sequence[str]) -> ReconcileResult:
        """``reconcile`` scoped to ``paths`` (vault-relative): what the fs-watcher runs per
        burst. Not a verb, on no surface. Same events as ``reconcile``."""
        async with self._write_scope(principal=SYNC_PRINCIPAL):  # index repair, allowed on a read-only server like the watcher
            return self._reconcile(paths)

    def _reconcile(self, paths: Sequence[str] | None) -> ReconcileResult:
        def emit(_type: str, _id: str, uri: str, op: ChangeOp) -> None:
            publish_change(self._events, parse_uri(uri), op, instance=self._layout.instance)

        report = run_reconcile(self._layout.vault_root, self._ontology.schemas, self._graph, self._indexes, on_change=emit, paths=paths)
        return ReconcileResult(
            created=report.created,
            modified=report.modified,
            deleted=report.deleted,
            orphan=report.orphan,
            summary=report.summary,
        )

    @verb.write(name="admin_baseline_validation", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.baseline_validation")
    async def baseline_validation(self) -> BaselineResult:
        """Seed / re-tighten the ratchet baseline (two-gate-validation D-3, CLI-only).

        Scans the whole vault, computes every current block-severity violation, and
        OVERWRITES ``.a2kay/validation-baseline.yml`` with the full ``path -> checks``
        map. Run once to accept a messy vault, and again after a cleanup to drop
        entries that no longer apply. An operator act, never an agent act.

        Reads every file (about 10 s at 20,000 entities); agent writes go on meanwhile.
        """
        vault = self._layout.vault_root
        baseline_path = self._layout.validation_baseline
        mapping: dict[str, list[str]] = {}
        if self._validation is not None:
            # The scan holds nothing; only writing the baseline file takes the write scope.
            mapping = await self._validation.seed_baseline(vault, baseline_path, self._write_scope)
        return BaselineResult(
            path=str(baseline_path.relative_to(vault)) if baseline_path.is_relative_to(vault) else str(baseline_path),
            nodes=len(mapping),
            checks=sum(len(v) for v in mapping.values()),
        )

    @verb.read(name="admin_audit_log", cache=False, surfaces=_CLI)
    @audited("admin.audit_log")
    async def audit_log(
        self,
        *,
        verb: str | None = None,
        principal: str | None = None,
        result_prefix: str | None = None,
        since: str | None = None,
        until: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Audit entries over every retained file, newest first. ``since``/``until`` are ISO
        8601 instants (a naive one is UTC)."""
        since_dt, until_dt = _parse_instant(since), _parse_instant(until, argument="until")
        if self._audit_store is None:
            return []
        entries = self._audit_store.query(
            verb=verb, principal=principal, result_prefix=result_prefix, since=since_dt, until=until_dt, limit=limit
        )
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

    @verb.read(name="admin_feedback_list", cache=False, surfaces=_CLI)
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
        since_dt = _parse_instant(since)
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

    @verb.read(name="admin_profile_get", cache=False, surfaces=_CLI)
    @audited("admin.profile_get")
    async def profile_get(self) -> ProfileResult:
        """Read the identity kernel (the vault's `profile` entity): its frontmatter and body."""
        kernel = self._store.get(_KERNEL)
        return ProfileResult(frontmatter=frontmatter_out(kernel, self._graph, self._ontology.schemas.get(kernel.type)), body=kernel.body)

    @verb.write(name="admin_profile_set", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.profile_set", redact=("body",))
    async def profile_set(self, *, body: str, frontmatter: dict[str, Any] | None = None) -> ProfileSetResult:
        """Write the identity kernel — an entity write like any other (a2kay-foc).

        `profile` is a core kind (ADR 0037), so the kernel is always an entity: the write
        takes the store's lock, is validated and reindexed, and publishes
        `profile.created`/`profile.updated` for subscribers.
        A body and frontmatter identical to what is there change nothing and say so.
        """
        fields = frontmatter or {}
        async with self._store.write():
            if self._store.exists(_KERNEL):
                saved = self._store.save(_KERNEL, fields=fields, body=body)
                entity, op, changed = saved.entity, "updated", saved.changed
            else:
                entity, op, changed = self._store.create("profile", id_=_KERNEL.id, fields=fields, body=body).entity, "created", True
        if changed:
            publish_change(self._events, _KERNEL, op, instance=self._layout.instance)
        return ProfileSetResult(path=self._store.locate(entity.ref), written=changed)

    @verb.write(name="admin_export_vault", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.export_vault")
    async def export_vault(self, *, dest: str) -> ExportResult:
        """Copy the vault to a plain-folder snapshot (exit-cost defense, S5; see ``files.export``).

        The copy runs in a worker thread: it lasts as long as the vault is big, and on the loop it stopped every request
        and health probe (a2kay-v115: 6 GB, 18 minutes)."""
        target = Path(dest) if "/" in dest else self._layout.vault_root.parent / dest
        count = await asyncio.to_thread(copy_vault, self._layout, target)
        return ExportResult(dest=str(target), files_copied=count)

    @verb.write(name="admin_resync_link_names", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.resync_link_names")
    async def resync_link_names(self) -> ResyncNamesResult:
        """Re-sync stale display names in ``[[anchor|name]]`` wikilinks (ADR 0030 D-4).

        For each link that carries a display name, if the resolved target's current
        title differs from that name, rewrite the display text to the title — the
        ``anchor`` and link integrity are never touched. A stale display name is not
        a broken link, so this is maintenance (CLI-only), never on the write path.
        Idempotent: a second run over already-synced names updates nothing.

        Reads every file (about 10 s at 20,000 entities); agent writes go on meanwhile.
        """
        out = await link_names.resync_link_names(self._store, self._graph, self._ontology.schemas, self._layout.vault_root)
        for ref in out.changed:
            publish_change(self._events, ref, "updated", instance=self._layout.instance)
        return ResyncNamesResult(links_updated=out.links_updated, files_changed=len(out.changed), skipped_non_entity=out.skipped_non_entity)

    # --- jobs (ADR 0018, CLI-only) ---------------------------------------

    @verb.read(name="admin_list_jobs", cache=False, surfaces=_CLI_API)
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
                    llm_provider=m.llm_provider if m else None,
                    timeout_seconds=m.timeout_seconds if m else 300,
                )
            )
        return out

    @verb.write(name="admin_run_job", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.run_job")
    async def run_job(self, *, name: str, args: dict[str, Any] | None = None, max_model_calls: int | None = None) -> JobRunReport:
        """Run a trusted job by name (refused if the vault is untrusted).

        ``args`` is an optional JSON object handed to the job over stdin (a job
        must declare ``run(ctx, args)`` to receive it); it is validated + size-
        capped by the service before the subprocess is spawned. CLI-only (D-4).
        ``max_model_calls`` lets this one run make up to that many model calls whatever
        the day's ceiling; each is still charged to the day (ADR 0078).
        """
        if max_model_calls is not None and (isinstance(max_model_calls, bool) or max_model_calls < 1):
            msg = "max_model_calls must be a positive integer"
            raise InvalidArgumentError(msg, hint="pass --max-model-calls N with N of 1 or more", details={"argument": "max_model_calls"})
        env = {MAX_MODEL_CALLS_ENV: str(max_model_calls)} if max_model_calls is not None else None
        registered = self._ontology.names()
        if self.job_spoke is None or self._leases is None:
            r = run_job_svc(self._layout, name, args=args, env_overrides=env, registered=registered)
        else:
            r = await self._run_job_looped_back(self.job_spoke, self._leases, name, args=args, env=env, registered=registered)
        return JobRunReport(name=r.name, status=r.status, duration_ms=r.duration_ms, result=r.result, error=r.error)

    async def _run_job_looped_back(
        self,
        job_spoke: Callable[[], AbstractAsyncContextManager[str]],
        leases: LeaseRegistry,
        name: str,
        *,
        args: dict[str, Any] | None,
        env: dict[str, str] | None,
        registered: Sequence[str],
    ) -> JobRunResult:
        """Run ``name`` through this process's spoke, off the loop the spoke answers on."""
        resolve_trusted_record(self._layout, name, registered=registered)  # refuse before a spoke opens
        spawner = JobSpawner(self._layout, leases, registered=lambda: registered)
        async with job_spoke() as url:
            started = datetime.now(UTC)
            r = await asyncio.to_thread(spawner.run, name, spoke_url=url, args=args, env_overrides=env)
            finished = datetime.now(UTC)
        with RunHistoryStore.open(self._layout.runs_db) as history:
            history.record(r, started_at=started, finished_at=finished)
        return r

    @verb.read(name="admin_job_status", cache=False, surfaces=_CLI_API)
    @audited("admin.job_status")
    async def job_status(self, *, name: str) -> JobStatusReport:
        """Report the last run of the job `name`: its status, duration, result or error."""
        # Run history is its own sidecar, never a build_components store (the
        # DirectCtx job subprocess re-opens those). Open it transiently to read the
        # last outcome.
        with RunHistoryStore.open(self._layout.runs_db) as history:
            row = history.last(name)
        if row is None:
            return JobStatusReport(name=name, found=False)
        return JobStatusReport(
            name=row.name, found=True, status=row.status, duration_ms=row.duration_ms, result=row.result, error=row.error
        )

    @verb.write(name="admin_trust_vault", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.trust_vault")
    async def trust_vault(self) -> TrustResult:
        """Trust this vault's jobs on this machine (recorded outside the vault)."""
        store = TrustStore(self._layout.trust_path)
        store.grant(self._layout.vault_root, self._layout.jobs_dir)
        return TrustResult(vault=str(self._layout.vault_root), trusted=True)

    @verb.write(name="admin_untrust_vault", surfaces=_CLI, destructive=True, idempotent=True)
    @audited("admin.untrust_vault")
    async def untrust_vault(self) -> TrustResult:
        """Stop trusting this vault's jobs on this machine; scheduled jobs are refused until trusted again."""
        store = TrustStore(self._layout.trust_path)
        store.revoke(self._layout.vault_root)
        return TrustResult(vault=str(self._layout.vault_root), trusted=False)

    @verb.read(name="admin_locate", cache=False, surfaces=_CLI)
    @audited("admin.locate")
    async def locate(self, *, ref: str) -> LocateResult:
        """Where an entity is stored: its vault-relative file, its attachment folder, its graph node.

        The one place a path is a result (mcp-wire-v2 D5): an operator's question, never an
        agent's, so it is CLI-only.
        """
        address = parse_anchor(ref)
        file = self._store.locate(address)
        entity = self._store.get(address)
        folder = attachments_dir(Path(file)).as_posix() if entity.meta is not None and entity.meta.attachments else None
        return LocateResult(ref=address.anchor, file=file, attachments=folder, node=str(address))


def _writable(path: Path) -> bool:
    return os.access(path, os.W_OK)


__all__ = ["AdminRouter"]
