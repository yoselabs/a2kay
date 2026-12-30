from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from threading import RLock
from typing import TYPE_CHECKING

import git_porcelain as git
from pydantic import TypeAdapter
from ruamel.yaml import YAMLError
from sqlite_sidecar import connect_read_only, from_text_utc

from a2kay.core.entity import parse_timestamp
from a2kay.core.error_root import A2KayError
from a2kay.core.link import parse_link
from a2kay.services.history.sync import MergeLock
from a2kay.services.history.sync.disclosure import disclose_files
from a2kay.services.history.sync.status import alert_text, read_status, sync_stopped
from a2kay.services.jobs.budgets import job_budgets
from a2kay.services.jobs.capability import JobCapability
from a2kay.services.jobs.manifest import discover_all, missing_kinds
from a2kay.services.jobs.outages import NETWORK_GRACE, network_run
from a2kay.vaultfiles.walk import read_document
from a2kay.wire.models.intro import JobWarning

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.ontology_store import OntologyStore

log = logging.getLogger(__name__)

REFUSAL_GRACE = timedelta(hours=2)
OVERDUE_WORK = timedelta(hours=24)
FAILURE_THRESHOLD = 3
HEALTH_TTL = timedelta(seconds=30)
_HOURS_PER_DAY = 24
_LINKS: TypeAdapter[list[str]] = TypeAdapter(list[str])
_ATTACHMENTS: TypeAdapter[list[dict[str, object]]] = TypeAdapter(list[dict[str, object]])
_READ_ERRORS = (git.GitError, A2KayError, OSError, sqlite3.Error, ValueError, YAMLError)


def _warning(subject: str, code: str, since: datetime, *, now: datetime, detail: tuple[str, str]) -> JobWarning:
    reason, fix = detail
    hours = max(0, int((now - since).total_seconds() // 3600))
    waited = f"{hours // _HOURS_PER_DAY} days" if hours >= _HOURS_PER_DAY else f"{hours} hours"
    return JobWarning(
        subject=subject,
        code=code,
        since=since,
        reason=reason,
        fix=fix,
        message=f"{subject} has waited {waited} (since {since.isoformat()}): {reason}; {fix}",
    )


class JobHealth:
    def __init__(
        self,
        layout: VaultLayout,
        graph: GraphReads,
        *,
        ontology: OntologyStore,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        capability: JobCapability | None = None,
    ) -> None:
        self._layout, self._graph, self._registered, self.now = layout, graph, ontology.names, now
        self._capability = capability or JobCapability(layout.registry_path, now=self._now)
        self._cached: list[JobWarning] = []
        self._sync_cached: list[JobWarning] = []
        self._no_transcript: set[str] = set()
        self._checked: datetime | None = None
        self._sync_since: datetime | None = None
        self._schemas = lambda: ontology.schemas
        self._lock = MergeLock(layout.vault_root, layout.history_status_path, graph=graph, schemas=self._schemas)
        self._guard = RLock()
        self._peers: list[JobWarning] = []

    def set_peers(self, warnings: list[JobWarning]) -> None:
        with self._guard:
            self._peers = list(warnings)

    def warnings(self) -> list[JobWarning]:
        with self._guard:
            local = self.local_warnings()
            subjects = {w.subject for w in self._peers}
            return [w for w in local if w.subject not in subjects or w.code not in {"provider_refused", "overdue"}] + self._peers

    def _now(self) -> datetime:
        return self.now()

    def affected_files(self) -> int:
        status = read_status(self._layout.history_status_path)
        return len(status.conflicted or (self._lock.conflicted() if self._lock.locked() else ()))

    def publishable_warnings(self) -> list[JobWarning]:
        warnings = []
        for warning in self.local_warnings():
            if warning.code in {"sync_stopped", "budget_refused", "repeated_failure"}:
                warnings.append(warning)
            elif warning.code == "provider_refused":
                try:
                    if any(status == "success" for status, _error, _at, _result in self._runs(warning.subject)):
                        warnings.append(warning)
                except _READ_ERRORS:
                    log.exception(
                        "could not read local job history for status publication; inspect the owner's local CLI",
                        exc_info=RuntimeError("details withheld"),
                    )
        return warnings

    def local_warnings(self) -> list[JobWarning]:
        with self._guard:
            now = self.now()
            try:
                self._sync_cached = self._sync(now)
            except _READ_ERRORS:
                log.exception("could not refresh sync warnings; inspect the owner's local CLI", exc_info=RuntimeError("details withheld"))
                self._sync_cached = [
                    _warning(
                        "sync",
                        "sync_stopped",
                        self._sync_since or now,
                        now=now,
                        detail=("sync status unavailable", "the owner should run `a2kay admin history_status` locally"),
                    )
                ]
            if self._checked is None or now >= self._checked + HEALTH_TTL:
                self._checked = now
                try:
                    self._cached = self._jobs(now)
                except _READ_ERRORS:
                    log.exception(
                        "could not refresh job warnings; inspect the owner's local CLI", exc_info=RuntimeError("details withheld")
                    )
            return [*self._sync_cached, *self._cached]

    def _sync(self, now: datetime) -> list[JobWarning]:
        status = read_status(self._layout.history_status_path)
        lock = self._lock
        locked = lock.locked()
        if not locked and not sync_stopped(status):
            self._sync_since = None
            return []
        self._sync_since = parse_timestamp(status.stopped_since) or self._sync_since or parse_timestamp(status.checked_at) or now
        files = status.conflicted or (lock.conflicted() if locked else ())
        reason = "merge conflict" if locked or status.state == "conflict" else alert_text(status.state)
        disclosed = disclose_files(self._layout.vault_root, files, self._graph, self._schemas())
        reason += f"; {disclosed.summary}; {status.unpushed} changes waiting to sync"
        fix = (
            "the owner should run `git status` in the vault, resolve all conflicts and commit, then run `a2kay sync`"
            if locked or status.state == "conflict"
            else "check `a2kay admin history_status`, fix the reported sync error, then run `a2kay sync`"
        )
        return [_warning("sync", "sync_stopped", self._sync_since, now=now, detail=(reason, fix))]

    def _waiting(self) -> dict[str, datetime]:
        oldest: dict[str, datetime] = {}
        held = self._held_calls()
        watermark = self._filed_call_watermark()
        local_watermark = self._local_read_watermark()
        self._no_transcript = set()
        after: str | None = None
        while nodes := self._graph.query_nodes(type_="conversation", where={"medium": "call"}, limit=200, after_uri=after):
            for node in nodes:
                props = self._graph.props_for(node.uri)
                arrivals = props.get("created", [])
                arrived = parse_timestamp(arrivals[0]) if arrivals else None
                if arrived is None:
                    continue
                names = []
                if props.get("minutes") == ["pending"] and node.uri not in held["write-call-minutes"]:
                    names.append("write-call-minutes")
                if props.get("started_at") and node.uri not in held["read-the-call"] and (watermark is None or arrived > watermark):
                    doc = read_document(self._layout.vault_root, node.path) if node.path else None
                    entries = _ATTACHMENTS.validate_python(doc.frontmatter.get("attachments") or [] if doc else [])
                    has_transcript = any(e.get("role") == "transcript" for e in entries)
                    if not has_transcript:
                        self._no_transcript.add("read-the-call")
                    if not has_transcript or local_watermark is None or arrived > local_watermark:
                        names.append("read-the-call")
                for name in names:
                    oldest[name] = min(oldest.get(name, arrived), arrived)
            after = nodes[-1].uri
        return oldest

    def _filed_call_watermark(self) -> datetime | None:
        refs: set[str] = set()
        after: str | None = None
        while tasks := self._graph.query_nodes(type_="task", limit=200, after_uri=after):
            for task in tasks:
                if self._graph.props_for(task.uri).get("firmness"):
                    refs.update(e.target_uri for e in self._graph.outgoing(task.uri) if e.edge_type == "derived_from" and e.target_uri)
            after = tasks[-1].uri
        arrivals = []
        for uri in refs:
            node = self._graph.get_node(uri)
            if node is None or node.type != "conversation":
                continue
            props = self._graph.props_for(uri)
            created = props.get("created", [])
            if props.get("medium") == ["call"] and created and (arrived := parse_timestamp(created[0])) is not None:
                arrivals.append(arrived)
        return max(arrivals, default=None)

    def _held_calls(self) -> dict[str, set[str]]:
        held: dict[str, set[str]] = {"write-call-minutes": set(), "read-the-call": set()}
        after: str | None = None
        while asks := self._graph.query_nodes(type_="ask", where={"asked_by": "write-call-minutes:split"}, limit=200, after_uri=after):
            for ask in asks:
                doc = read_document(self._layout.vault_root, ask.path) if ask.path else None
                if doc is None or doc.frontmatter.get("answer"):
                    continue
                about = _LINKS.validate_python(doc.frontmatter.get("about") or [])
                link = parse_link(about[0], {"conversation"}) if about else None
                if link is not None and link.ref is not None:
                    held["write-call-minutes"].add(str(link.ref))
            after = asks[-1].uri
        return held

    def _runs(self, name: str) -> list[tuple[str, str | None, str, str | None]]:
        if not self._layout.runs_db.exists():
            return []
        with closing(connect_read_only(self._layout.runs_db)) as conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'job_runs'").fetchone():
                return []
            return conn.execute(
                "SELECT status, error, started_at, result FROM job_runs WHERE name = ? ORDER BY finished_at DESC, rowid DESC",
                (name,),
            ).fetchall()

    def _local_read_watermark(self) -> datetime | None:
        for status, _error, at, result in self._runs("read-the-call"):
            counts = json.loads(result) if result else None
            if (
                status == "success"
                and isinstance(counts, dict)
                and counts.get("read", 0) > 0
                and counts.get("remaining") == 0
                and not any(counts.get(k) for k in ("failed", "blocked"))
            ):
                return from_text_utc(at)
        return None

    def _failed(self, name: str) -> tuple[datetime, str | None] | None:
        streak: list[datetime] = []
        network: list[datetime] = []
        runs = self._runs(name)
        for status, _error, at, result in runs:
            if status == "skipped":
                continue
            if status != "failed" or not network_run(json.loads(result) if result else None):
                break
            network.append(from_text_utc(at))
        if network:
            since = min(network)
            if self.now() - since < NETWORK_GRACE:
                return since, None
            return since, "network unavailable for at least four hours; job retries with backoff"
        failed_runs: list[datetime] = []
        for status, _error, at, result in runs:
            counts = json.loads(result) if result else None
            reported = isinstance(counts, dict) and any(isinstance(counts.get(k), int) and counts[k] > 0 for k in ("failed", "blocked"))
            if status not in {"failed", "timed-out"} and not reported:
                break
            if status in {"failed", "timed-out"}:
                failed_runs.append(from_text_utc(at))
            streak.append(from_text_utc(at))
        if len(streak) >= FAILURE_THRESHOLD:
            return min(failed_runs or streak), f"{len(streak)} consecutive failures: job reported failed or blocked work"
        return None

    def _jobs(self, now: datetime) -> list[JobWarning]:
        waiting = self._waiting()
        budgets = {r.job: r for r in job_budgets(self._layout)}
        warnings = []
        for record in discover_all(self._layout.jobs_dir):
            meta = record.meta
            if not record.valid or meta is None or missing_kinds(meta, self._registered()):
                continue
            if "llm" in meta.needs and self._capability.refusal(meta.llm_provider) is not None:
                arrived = waiting.get(meta.name)
                if arrived is not None and now - arrived >= OVERDUE_WORK:
                    fix = "check the server that runs model jobs (its daily limit and login), or set up the configured provider here"
                    reason = "no server has completed it in a day; this server cannot run it (provider unavailable)"
                    warnings.append(_warning(meta.name, "provider_refused", arrived, now=now, detail=(reason, fix)))
                continue
            failed = self._failed(meta.name)
            if (failed is not None and failed[1] is None) or (failed is None and meta.name not in waiting):
                continue
            since = failed[0] if failed else waiting[meta.name]
            age = now - since
            code, reason, fix = (
                "overdue",
                "work is still waiting; no server has completed it",
                f"inspect `a2kay admin job_status --name {meta.name}` and run the job after fixing the cause",
            )
            budget = budgets.get(meta.name)
            if failed and failed[1] is not None:
                code, reason = "repeated_failure", failed[1]
            elif age >= REFUSAL_GRACE and budget is not None and (budget.error or budget.limit == 0):
                code, reason = "budget_refused", "invalid daily limit on this machine" if budget.error else "no daily limit on this machine"
                fix = f"set llm.daily_attempt_limits.{meta.name} to a positive integer in the machine registry"
            elif age < OVERDUE_WORK:
                continue
            if code == "overdue" and meta.name in self._no_transcript:
                reason = "no transcript yet; call work is still waiting"
                fix = "attach a transcript to the waiting call, then run read-the-call"
            warnings.append(_warning(meta.name, code, since, now=now, detail=(reason, fix)))
        return sorted(warnings, key=lambda w: w.subject)


class JobNotices:
    def __init__(self, health: JobHealth) -> None:
        self._health = health
        self._sessions: dict[str, set[tuple[str, str, datetime]]] = {}

    def line(self, session: str) -> str | None:
        warnings = [w for w in self._health.warnings() if w.subject != "sync" or w.code.startswith("peer:")]
        previous = self._sessions.get(session, set())
        self._sessions[session] = {w.identity for w in warnings}
        new = [w.message for w in warnings if w.identity not in previous]
        return "Warning: " + " | ".join(new) + ". Please tell the owner." if new else None
