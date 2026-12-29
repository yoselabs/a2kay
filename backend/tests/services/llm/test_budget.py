from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, override

import pytest
from sqlite_sidecar import connect_read_only

from a2kay.core.typed_errors import ModelBudgetExceededError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.llm.budget import BudgetedLLM, ModelAnswers, ModelAttempts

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
    with RunHistoryStore.open(path, keep=0):
        pass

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


class _Provider:
    def __init__(self, name: str = "demo") -> None:
        self.name = name
        self.calls = 0
        self.answer = "kept text"

    def available(self) -> bool:
        return True

    def complete(self, prompt: str, *, model: str | None = None) -> str:
        self.calls += 1
        return self.answer


@pytest.mark.parametrize("answer", ["kept text", ""])
@pytest.mark.parametrize("limit", [0, 1])
def test_a_kept_answer_survives_restart_and_bypasses_both_limits(tmp_path: Path, answer: str, limit: int) -> None:
    attempts = ModelAttempts(tmp_path / "runs.sqlite")
    provider = _Provider()
    provider.answer = answer
    first = BudgetedLLM(provider, job="minutes", limit=1, attempts=attempts)
    assert first.complete("harbor", model="demo-model") == answer
    assert first.completed
    restarted = BudgetedLLM(provider, job="minutes", limit=limit, attempts=ModelAttempts(attempts.path), run_cap=0)
    assert restarted.complete("harbor", model="demo-model") == answer
    assert restarted.completed
    assert restarted.calls == 0
    assert provider.calls == attempts.used("minutes") == 1


@pytest.mark.parametrize(
    ("job", "provider_name", "model", "prompt"),
    [
        ("other-job", "demo", None, "harbor"),
        ("minutes", "other-provider", None, "harbor"),
        ("minutes", "demo", "other-model", "harbor"),
        ("minutes", "demo", "", "harbor"),
        ("minutes", "demo", None, "harbor\n"),
    ],
)
def test_every_input_to_the_answer_key_matters(tmp_path: Path, job: str, provider_name: str, model: str | None, prompt: str) -> None:
    attempts = ModelAttempts(tmp_path / "runs.sqlite")
    provider = _Provider()
    BudgetedLLM(provider, job="minutes", limit=1, attempts=attempts).complete("harbor")
    provider.name = provider_name
    changed = BudgetedLLM(provider, job=job, limit=3, attempts=attempts)
    assert changed.complete(prompt, model=model) == "kept text"
    assert changed.calls == 1
    assert provider.calls == 2


def test_an_unkept_answer_still_needs_an_attempt(tmp_path: Path) -> None:
    attempts = ModelAttempts(tmp_path / "runs.sqlite")
    provider = _Provider()
    llm = BudgetedLLM(provider, job="minutes", limit=0, attempts=attempts)
    with pytest.raises(ModelBudgetExceededError):
        llm.complete("harbor")
    assert not llm.completed
    assert provider.calls == attempts.used("minutes") == 0


def test_reject_keeps_the_row_and_allows_a_fresh_answer(tmp_path: Path) -> None:
    attempts = ModelAttempts(tmp_path / "runs.sqlite")
    provider = _Provider()
    llm = BudgetedLLM(provider, job="minutes", limit=2, attempts=attempts)
    llm.complete("harbor", model="demo-model")
    llm.reject("harbor", model="demo-model")
    with closing(connect_read_only(attempts.path)) as conn:
        assert conn.execute("SELECT answer, rejected FROM model_answers").fetchall() == [("kept text", 1)]
    provider.answer = "usable text"
    restarted = BudgetedLLM(provider, job="minutes", limit=2, attempts=ModelAttempts(attempts.path))
    assert restarted.complete("harbor", model="demo-model") == "usable text"
    assert restarted.complete("harbor", model="demo-model") == "usable text"
    assert provider.calls == attempts.used("minutes") == 2
    with closing(connect_read_only(attempts.path)) as conn:
        assert conn.execute("SELECT answer, rejected FROM model_answers").fetchall() == [("usable text", 0)]


class _InterruptedAttempts(ModelAttempts):
    @override
    def finish(self, attempt: int, outcome: str) -> None:
        raise InterruptedError


def test_the_answer_is_kept_before_finishing_or_returning_the_attempt(tmp_path: Path) -> None:
    attempts = _InterruptedAttempts(tmp_path / "runs.sqlite")
    provider = _Provider()
    with pytest.raises(InterruptedError):
        BudgetedLLM(provider, job="minutes", limit=1, attempts=attempts).complete("harbor")
    restarted = BudgetedLLM(provider, job="minutes", limit=0, attempts=ModelAttempts(attempts.path))
    assert restarted.complete("harbor") == "kept text"
    assert provider.calls == attempts.used("minutes") == 1


class _FullAnswers(ModelAnswers):
    @override
    def keep(self, key: str, job: str, model: str | None, answer: str) -> None:
        msg = "disk full"
        raise OSError(msg)


def test_an_answer_that_cannot_be_kept_is_never_returned(tmp_path: Path) -> None:
    attempts = ModelAttempts(tmp_path / "runs.sqlite")
    llm = BudgetedLLM(_Provider(), job="minutes", limit=1, attempts=attempts)
    llm.answers = _FullAnswers(attempts.path)
    with pytest.raises(OSError, match="disk full"):
        llm.complete("harbor")
    assert not llm.completed
    assert attempts.used("minutes") == 1
