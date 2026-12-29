from __future__ import annotations

import hashlib
import json
from contextlib import closing
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

from sqlite_sidecar import connect, connect_read_only

from a2kay.core.typed_errors import InvalidArgumentError, ModelBudgetExceededError
from a2kay.services.llm.select import _read_llm_config

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.llm.select import LLMAdapter

_TABLE = """CREATE TABLE IF NOT EXISTS model_attempts (
    id INTEGER PRIMARY KEY, job TEXT NOT NULL, day TEXT NOT NULL,
    reserved_at TEXT NOT NULL, outcome TEXT NOT NULL DEFAULT 'reserved'
)"""
_REFUSALS = "CREATE TABLE IF NOT EXISTS model_budget_refusals (job TEXT NOT NULL, day TEXT NOT NULL, PRIMARY KEY(job, day))"
_ANSWERS = """CREATE TABLE IF NOT EXISTS model_answers (
    key TEXT PRIMARY KEY, job TEXT NOT NULL, model TEXT, answered_at TEXT NOT NULL,
    answer TEXT NOT NULL, rejected INTEGER NOT NULL DEFAULT 0
)"""


def daily_limit(registry_path: Path, job: str) -> int:
    limits = _read_llm_config(registry_path).get("daily_attempt_limits", {})
    value = limits.get(job, 0) if isinstance(limits, dict) else None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        msg = "invalid model daily attempt limit"
        raise InvalidArgumentError(
            msg,
            hint=f"set llm.daily_attempt_limits.{job} to a nonnegative integer in the machine registry",
        )
    return value


def spent_today(layout: VaultLayout, job: str, now: datetime) -> bool:
    store = ModelAttempts(layout.runs_db, clock=lambda: now)
    if not store.refused(job):
        return False
    try:
        return store.used(job) >= daily_limit(layout.registry_path, job)
    except InvalidArgumentError:
        return False


class ModelAttempts:
    def __init__(self, path: Path, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.path, self.clock = path, clock

    def used(self, job: str, *, day: str | None = None) -> int:
        if not self.path.exists():
            return 0
        with closing(connect_read_only(self.path)) as conn:
            if conn.execute("SELECT name FROM sqlite_master WHERE name = 'model_attempts'").fetchone() is None:
                return 0
            date = day or self.clock().astimezone(UTC).date().isoformat()
            row = cast("tuple[int]", conn.execute("SELECT count(*) FROM model_attempts WHERE job = ? AND day = ?", (job, date)).fetchone())
            return row[0]

    def refused(self, job: str, *, day: str | None = None) -> bool:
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
        now = self.clock().astimezone(UTC)
        day = now.date().isoformat()
        with closing(connect(self.path)) as conn:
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
        with closing(connect(self.path)) as conn:
            conn.execute("UPDATE model_attempts SET outcome = ? WHERE id = ?", (outcome, attempt))


class ModelAnswers:
    def __init__(self, path: Path, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.path, self.clock = path, clock

    def get(self, key: str) -> str | None:
        if not self.path.exists():
            return None
        with closing(connect_read_only(self.path)) as conn:
            if conn.execute("SELECT name FROM sqlite_master WHERE name = 'model_answers'").fetchone() is None:
                return None
            row: tuple[str] | None = conn.execute("SELECT answer FROM model_answers WHERE key = ? AND rejected = 0", (key,)).fetchone()
            return row[0] if row is not None else None

    def keep(self, key: str, job: str, model: str | None, answer: str) -> None:
        with closing(connect(self.path)) as conn:
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute(_ANSWERS)
            conn.execute(
                """INSERT INTO model_answers(key, job, model, answered_at, answer) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET answered_at = excluded.answered_at, answer = excluded.answer, rejected = 0""",
                (key, job, model, self.clock().astimezone(UTC).isoformat(), answer),
            )

    def reject(self, key: str) -> None:
        with closing(connect(self.path)) as conn:
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute(_ANSWERS)
            conn.execute("UPDATE model_answers SET rejected = 1 WHERE key = ?", (key,))


class BudgetedLLM:
    def __init__(self, inner: LLMAdapter, *, job: str, limit: int, attempts: ModelAttempts, run_cap: int | None = None) -> None:
        self._inner, self.job, self.limit, self.attempts = inner, job, limit, attempts
        self.answers = ModelAnswers(attempts.path, clock=attempts.clock)
        self.name = inner.name
        self.completed = False
        self.run_cap, self.calls = run_cap, 0

    def available(self) -> bool:
        return self._inner.available()

    def _key(self, prompt: str, model: str | None) -> str:
        return hashlib.sha256(json.dumps([self.job, self._inner.name, model, prompt]).encode()).hexdigest()

    def reject(self, prompt: str, *, model: str | None = None) -> None:
        self.answers.reject(self._key(prompt, model))

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        key = self._key(prompt, model)
        kept = self.answers.get(key)
        if kept is not None:
            self.completed = True
            return kept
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
            self.answers.keep(key, self.job, model, result)
        except BaseException:
            self.attempts.finish(attempt, "failed")
            raise
        self.attempts.finish(attempt, "succeeded")
        self.completed = True
        return result
