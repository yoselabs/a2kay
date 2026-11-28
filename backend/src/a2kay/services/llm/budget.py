"""Per-job UTC-day attempt ceilings. Reservations commit before provider invocation.

The accounting table shares runs.sqlite, but run-history retention never touches it.
A process killed during a completion leaves a charged reservation. No prompt, response,
or guessed token/currency total is stored. Operator limits live in the machine registry.
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

from sqlite_sidecar import connect, connect_read_only

from a2kay.core.typed_errors import InvalidArgumentError, ModelBudgetExceededError
from a2kay.services.jobs.manifest import discover_all
from a2kay.services.llm.select import _read_llm_config
from a2kay.wire.models import ModelBudgetSummary, SchemaFindingRow

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.services.llm.select import LLMAdapter

_TABLE = """CREATE TABLE IF NOT EXISTS model_attempts (
    id INTEGER PRIMARY KEY, job TEXT NOT NULL, day TEXT NOT NULL,
    reserved_at TEXT NOT NULL, outcome TEXT NOT NULL DEFAULT 'reserved'
)"""
_REFUSALS = "CREATE TABLE IF NOT EXISTS model_budget_refusals (job TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY(job, day))"


def daily_limit(registry_path: Path, job: str) -> int:
    """Read an explicit nonnegative limit; missing is zero, malformed is refused."""
    limits = _read_llm_config(registry_path).get("daily_attempt_limits", {})
    value = limits.get(job, 0) if isinstance(limits, dict) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        msg = "invalid model daily attempt limit"
        raise InvalidArgumentError(
            msg,
            hint=f"set llm.daily_attempt_limits.{job} to a nonnegative integer in the machine registry",
        )
    return value


@dataclass(frozen=True)
class BudgetStatus:
    job: str
    day: str
    limit: int
    used: int
    error: str | None = None
    refused: bool = False

    @property
    def exhausted(self) -> bool:
        return self.error is not None or self.used >= self.limit


def job_budgets(layout: VaultLayout) -> list[BudgetStatus]:
    """Read model jobs and accounting without probing a provider or creating a store."""
    store = ModelAttempts(layout.runs_db)
    day = store.clock().astimezone(UTC).date().isoformat()
    rows: list[BudgetStatus] = []
    for record in discover_all(layout.jobs_dir):
        meta = record.meta
        if not record.valid or meta is None or "llm" not in meta.needs:
            continue
        try:
            limit = daily_limit(layout.registry_path, meta.name)
            error = None
        except InvalidArgumentError as exc:
            limit, error = 0, str(exc)
        rows.append(BudgetStatus(meta.name, day, limit, store.used(meta.name, day=day), error, store.refused(meta.name, day=day)))
    return rows


def budget_findings(rows: list[BudgetStatus]) -> list[SchemaFindingRow]:
    """Doctor findings name the job and the explicit configuration needed to unblock it."""
    return [
        SchemaFindingRow(
            type="job",
            check="model_budget_exhausted",
            reason=f"{r.job}: {r.error or f'{r.used}/{r.limit} attempts used on {r.day} UTC'}; "
            f"review llm.daily_attempt_limits.{r.job} in the machine registry; default zero; no dollar ceiling",
        )
        for r in rows
        if r.error or (r.exhausted and r.refused)
    ]


def budget_summary(layout: VaultLayout) -> ModelBudgetSummary | None:
    """Bounded aggregate for the explicitly requested stats view."""
    rows = [r for r in job_budgets(layout) if r.used or r.refused or r.error]
    if not rows:
        return None
    return ModelBudgetSummary(day=rows[0].day, jobs=len(rows), attempts=sum(r.used for r in rows), exhausted=sum(r.exhausted for r in rows))


def spent_today(layout: VaultLayout, job: str, now: datetime) -> bool:
    """Whether the limit refused ``job`` on ``now``'s UTC day and still would.

    The scheduler starts no such run: it could only be refused again, and a refused run still
    reads the vault and records its failure (a2kay-ypd8). A raised limit or a new UTC day lifts it.
    A malformed limit is not spent: the run reports it.
    """
    store = ModelAttempts(layout.runs_db, clock=lambda: now)
    if not store.refused(job):
        return False
    try:
        return store.used(job) >= daily_limit(layout.registry_path, job)
    except InvalidArgumentError:
        return False


class ModelAttempts:
    """Atomic reservations shared by every execution path and preserved across restarts."""

    def __init__(self, path: Path, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.path, self.clock = path, clock

    def used(self, job: str, *, day: str | None = None) -> int:
        """Read usage without creating a database or table."""
        if not self.path.exists():
            return 0
        with closing(connect_read_only(self.path)) as conn:
            if conn.execute("SELECT name FROM sqlite_master WHERE name = 'model_attempts'").fetchone() is None:
                return 0
            date = day or self.clock().astimezone(UTC).date().isoformat()
            row = cast("tuple[int]", conn.execute("SELECT count(*) FROM model_attempts WHERE job = ? AND day = ?", (job, date)).fetchone())
            return row[0]

    def refused(self, job: str, *, day: str | None = None) -> bool:
        """Whether an actual budget refusal remains unresolved today; idle jobs are not failures."""
        if not self.path.exists():
            return False
        with closing(connect_read_only(self.path)) as conn:
            if conn.execute("SELECT name FROM sqlite_master WHERE name = 'model_budget_refusals'").fetchone() is None:
                return False
            date = day or self.clock().astimezone(UTC).date().isoformat()
            row = cast(
                "tuple[int] | None", conn.execute("SELECT 1 FROM model_budget_refusals WHERE job = ? AND day = ?", (job, date)).fetchone()
            )
            return row is not None

    def reserve(self, job: str, limit: int) -> int:
        """Commit one charged attempt, or refuse before the provider is called."""
        now = self.clock().astimezone(UTC)
        day = now.date().isoformat()
        with closing(connect(self.path)) as conn:
            # Accounting must survive power loss as well as process death before the provider runs.
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute(_TABLE)
            conn.execute(_REFUSALS)
            conn.execute("CREATE INDEX IF NOT EXISTS model_attempts_by_job_day ON model_attempts(job, day)")
            row = conn.execute(
                """INSERT INTO model_attempts(job, day, reserved_at)
                SELECT ?1, ?2, ?3 WHERE (SELECT count(*) FROM model_attempts WHERE job = ?1 AND day = ?2) < ?4
                RETURNING id""",
                (job, day, now.isoformat(), limit),
            ).fetchone()
            if row is None:
                conn.execute("INSERT OR IGNORE INTO model_budget_refusals(job, day) VALUES (?, ?)", (job, day))
            else:
                conn.execute("DELETE FROM model_budget_refusals WHERE job = ? AND day = ?", (job, day))
        if row is None:
            msg = f"daily model attempt limit reached for {job}"
            raise ModelBudgetExceededError(
                msg,
                hint=f"wait until the next UTC day, or have the owner raise llm.daily_attempt_limits.{job} in a2kay's registry.yml; "
                "a job with no limit set gets zero attempts",
                details={"job": job, "day": day, "limit": limit, "used": self.used(job, day=day)},
            )
        return cast("int", row[0])

    def finish(self, attempt: int, outcome: str) -> None:
        """Mark the reserved attempt; neither failure nor success refunds it."""
        with closing(connect(self.path)) as conn:
            conn.execute("UPDATE model_attempts SET outcome = ? WHERE id = ?", (outcome, attempt))


class BudgetedLLM:
    """The same job-facing adapter, with a reservation before every completion."""

    def __init__(self, inner: LLMAdapter, *, job: str, limit: int, attempts: ModelAttempts, run_cap: int | None = None) -> None:
        self._inner, self.job, self.limit, self.attempts = inner, job, limit, attempts
        self.name = inner.name
        self.completed = False
        # An owner's by-hand bound for this run, in place of the day's ceiling (MAX_MODEL_CALLS_ENV).
        self.run_cap, self.calls = run_cap, 0

    def available(self) -> bool:
        return self._inner.available()

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        if self.run_cap is None:
            attempt = self.attempts.reserve(self.job, self.limit)
        elif self.calls < self.run_cap:
            attempt = self.attempts.reserve(self.job, self.attempts.used(self.job) + 1)
        else:
            msg = f"this run's model call bound is spent for {self.job}"
            raise ModelBudgetExceededError(
                msg,
                hint=f"the run was started with --max-model-calls {self.run_cap}; run it again with a higher bound",
                details={"job": self.job, "max_model_calls": self.run_cap},
            )
        self.calls += 1
        try:
            result = self._inner.complete(prompt, model=model)
        except BaseException:
            self.attempts.finish(attempt, "failed")
            raise
        self.attempts.finish(attempt, "succeeded")
        self.completed = True
        return result
