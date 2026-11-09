"""Durable pre-call reservations, independent of job-history retention."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import ModelBudgetExceededError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.llm.budget import ModelAttempts

if TYPE_CHECKING:
    from pathlib import Path


def test_reservations_survive_restart_and_only_reset_on_a_new_utc_day(tmp_path: Path) -> None:
    now = datetime(2026, 11, 9, 23, 59, tzinfo=UTC)
    path = tmp_path / "runs.sqlite"
    store = ModelAttempts(path, clock=lambda: now)
    attempt = store.reserve("minutes", 1)
    store.finish(attempt, "failed")
    restarted = ModelAttempts(path, clock=lambda: now)
    with pytest.raises(ModelBudgetExceededError):
        restarted.reserve("minutes", 1)
    assert restarted.refused("minutes")
    now += timedelta(minutes=1)
    assert restarted.used("minutes") == 0
    assert not restarted.refused("minutes")
    restarted.reserve("minutes", 1)
    assert restarted.used("minutes") == 1
    assert restarted.used("another-job") == 0


def test_competing_workers_cannot_reserve_past_the_limit(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"

    def attempt(_: int) -> bool:
        try:
            ModelAttempts(path).reserve("minutes", 3)
        except ModelBudgetExceededError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=8) as workers:
        assert sum(workers.map(attempt, range(16))) == 3
    assert ModelAttempts(path).used("minutes") == 3


def test_an_interrupted_attempt_stays_charged_when_run_history_is_pruned(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    ModelAttempts(path).reserve("minutes", 1)
    with RunHistoryStore.open(path, keep=0):
        pass
    with pytest.raises(ModelBudgetExceededError):
        ModelAttempts(path).reserve("minutes", 1)
