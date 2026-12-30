from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from git_porcelain import Commit, Identity

from a2kay.routers.job_health import HEALTH_TTL, JobHealth, JobNotices, read_call_watermark
from a2kay.services.graph.store import Node
from a2kay.services.history.sync.status import HistoryStatus
from a2kay.services.jobs.history import JobRunResult, RunHistoryStore
from a2kay.services.jobs.status_notes import StatusIssue, StatusNote

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault

pytestmark = pytest.mark.usefixtures("ready_model_providers")

_ARRIVED = datetime(2026, 12, 27, 10, tzinfo=UTC)
_URI = "kay://entity/conversation/2026-12-27_10-00-00Z"


def _pending(vault: Vault, *, pending: bool = True, path: str = "") -> None:
    vault.graph.upsert_node(
        Node(
            uri=_URI,
            type="conversation",
            id="2026-12-27_10-00-00Z",
            path=path,
            props=(
                ("medium", "call"),
                ("created", _ARRIVED.isoformat()),
                ("started_at", _ARRIVED.isoformat()),
                *(((("minutes", "pending"),)) if pending else ()),
            ),
        )
    )


def _health(vault: Vault, monkeypatch: pytest.MonkeyPatch, clock: list[datetime]) -> JobHealth:
    vault.layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (vault.layout.jobs_dir / "minutes.py").write_text(
        "__a2kay_job__ = {'name': 'write-call-minutes', 'needs': ['llm']}\ndef run(ctx): return None\n"
    )
    vault.layout.registry_path.parent.mkdir(parents=True, exist_ok=True)
    vault.layout.registry_path.write_text("llm:\n  daily_attempt_limits:\n    write-call-minutes: 10\n")

    def no_commits(*args: object, **kwargs: object) -> list[Commit]:
        return []

    monkeypatch.setattr("git_porcelain.log_grep", no_commits)
    _pending(vault)
    return JobHealth(vault.layout, vault.graph, registered=list, now=lambda: clock[0])


@pytest.mark.parametrize(
    ("status", "result"), [("failed", None), ("timed-out", None), ("success", {"failed": 1}), ("success", {"blocked": 1})]
)
def test_three_failed_attempts_include_jobs_that_report_failure_in_their_result(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, status: str, result: object
) -> None:
    clock = [_ARRIVED + timedelta(hours=1)]
    health = _health(vault, monkeypatch, clock)
    with RunHistoryStore.open(vault.layout.runs_db) as history:
        for _ in range(3):
            history.record(JobRunResult("write-call-minutes", status, 1, result=result), started_at=clock[0], finished_at=clock[0])
    assert [w.code for w in health.warnings()] == ["repeated_failure"]
    _pending(vault, pending=False)
    with RunHistoryStore.open(vault.layout.runs_db) as history:
        history.record(JobRunResult("write-call-minutes", "success", 1), started_at=clock[0], finished_at=clock[0])
    clock[0] += HEALTH_TTL
    assert health.warnings() == []


def test_live_health_reads_are_cached_without_creating_files(vault: Vault, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [_ARRIVED + timedelta(days=2)]
    health = _health(vault, monkeypatch, clock)
    assert not vault.layout.runs_db.exists()
    first = health.warnings()
    assert len(first) == 1
    assert first[0].code == "overdue"
    _pending(vault, pending=False)
    assert health.warnings() == first
    clock[0] += HEALTH_TTL
    assert health.warnings() == []
    assert not vault.layout.runs_db.exists()


def test_read_call_watermark_ignores_asks_and_accepts_another_servers_work(vault: Vault, monkeypatch: pytest.MonkeyPatch) -> None:
    def commit(at: datetime, path: str) -> Commit:
        return Commit(
            "fictional",
            at,
            Identity("job:read-the-call", "job@a2kay.invalid"),
            "Write",
            (("A2kay-Principal", "job:read-the-call"),),
            (path,),
        )

    commits = [commit(_ARRIVED + timedelta(days=1), "Asks/001-help.md"), commit(_ARRIVED, "Tasks/001-plan.md")]

    def log(*args: object, **kwargs: object) -> list[Commit]:
        return commits

    monkeypatch.setattr("git_porcelain.log_grep", log)
    assert read_call_watermark(vault.layout) == _ARRIVED


def test_read_call_waiting_work_clears_when_a_peer_commits_its_output(vault: Vault, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [_ARRIVED + timedelta(days=2)]
    health = _health(vault, monkeypatch, clock)
    (vault.layout.jobs_dir / "read.py").write_text(
        "__a2kay_job__ = {'name': 'read-the-call', 'needs': ['llm']}\ndef run(ctx): return None\n"
    )
    assert {w.subject for w in health.warnings()} == {"read-the-call", "write-call-minutes"}
    done = Commit(
        "fictional-peer-output",
        _ARRIVED + timedelta(hours=1),
        Identity("job:read-the-call", "job@a2kay.invalid"),
        "Write",
        (("A2kay-Principal", "job:read-the-call"),),
        ("Tasks/001-plan.md",),
    )

    def log(*args: object, **kwargs: object) -> list[Commit]:
        return [done]

    monkeypatch.setattr("git_porcelain.log_grep", log)
    clock[0] += HEALTH_TTL
    assert [w.subject for w in health.warnings()] == ["write-call-minutes"]


def test_an_actual_merge_lock_warns_before_the_sync_snapshot_catches_up(vault: Vault, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [_ARRIVED + timedelta(hours=1)]
    health = _health(vault, monkeypatch, clock)
    folder = vault.layout.vault_root / ".git"
    folder.mkdir(exist_ok=True)
    (folder / "MERGE_HEAD").write_text("fictional-merge")
    unavailable = [False]

    def git_dir(*args: object, **kwargs: object) -> Path:
        return folder

    def unmerged(*args: object, **kwargs: object) -> list[str]:
        if unavailable[0]:
            msg = "Fictional sync read failure"
            raise OSError(msg)
        return ["Tasks/001-plan.md"]

    monkeypatch.setattr("git_porcelain.git_dir", git_dir)
    monkeypatch.setattr("git_porcelain.unmerged_paths", unmerged)
    warnings = health.warnings()
    assert len(warnings) == 1
    assert warnings[0].subject == "sync"
    assert "merge conflict" in warnings[0].reason
    assert "Tasks/001-plan.md" in warnings[0].message
    assert warnings[0].since == clock[0]
    assert "a2kay sync" in warnings[0].fix
    unavailable[0] = True
    clock[0] += timedelta(days=2)
    refreshed = health.warnings()
    assert refreshed[0] == warnings[0]
    assert refreshed[1].subject == "write-call-minutes"


def test_any_job_failure_streak_clears_only_on_good_run(vault: Vault, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [_ARRIVED]
    health = _health(vault, monkeypatch, clock)
    (vault.layout.jobs_dir / "match.py").write_text("__a2kay_job__ = {'name': 'match-evidence'}\ndef run(ctx): return None\n")
    with RunHistoryStore.open(vault.layout.runs_db) as history:
        for hour in range(5):
            at = _ARRIVED + timedelta(hours=hour)
            history.record(JobRunResult("match-evidence", "failed", 1), started_at=at, finished_at=at)
        clock[0] += timedelta(hours=5)
        warning = next(w for w in health.warnings() if w.subject == "match-evidence")
        assert warning.since == _ARRIVED
        history.record(JobRunResult("match-evidence", "success", 1), started_at=clock[0], finished_at=clock[0])
    clock[0] += HEALTH_TTL
    assert all(w.subject != "match-evidence" for w in health.warnings())


@pytest.mark.parametrize("hours", [None, 3, 23, 24, 25])
@pytest.mark.parametrize("limit", [0, 10])
def test_incapable_server_ignores_old_failures_and_waits_for_overdue_work(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, hours: int | None, limit: int
) -> None:
    clock = [_ARRIVED + timedelta(days=18)]
    health = _health(vault, monkeypatch, clock)
    vault.layout.registry_path.write_text(f"llm:\n  daily_attempt_limits:\n    write-call-minutes: {limit}\n")

    def unavailable(_self: object) -> bool:
        return False

    for adapter in ("claude_code_cli.ClaudeCodeCliAdapter", "codex_cli.CodexCliAdapter"):
        monkeypatch.setattr(f"any_llm.providers.{adapter}.available", unavailable)
    with RunHistoryStore.open(vault.layout.runs_db) as history:
        for _ in range(1000):
            history.record(
                JobRunResult("write-call-minutes", "failed", 1, error="NoProviderError"),
                started_at=_ARRIVED,
                finished_at=_ARRIVED,
            )
    _pending(vault, pending=hours is not None)
    if hours is not None:
        clock[0] = _ARRIVED + timedelta(hours=hours)
    warnings = health.warnings()
    if hours is None or hours < 24:
        assert warnings == []
    else:
        assert len(warnings) == 1
        assert warnings[0].code == "provider_refused"
        assert warnings[0].since == _ARRIVED
        assert "provider" in warnings[0].reason.lower()
        assert "consecutive failures" not in warnings[0].message


@pytest.mark.parametrize("fault", ["registry", "sqlite", "git", "graph"])
def test_warning_read_failure_keeps_jobs_and_refreshes_sync(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, fault: str, caplog: pytest.LogCaptureFixture
) -> None:
    clock = [_ARRIVED + timedelta(days=2)]
    health = _health(vault, monkeypatch, clock)
    previous = health.warnings()
    if fault == "registry":
        vault.layout.registry_path.write_text("llm: [invalid yaml")
    elif fault == "sqlite":
        vault.layout.runs_db.parent.mkdir(parents=True, exist_ok=True)
        vault.layout.runs_db.write_bytes(b"not a database")
    elif fault == "graph":
        vault.graph.close()
    else:

        def broken_git(*args: object, **kwargs: object) -> list[Commit]:
            msg = "Fictional git read failure"
            raise OSError(msg)

        monkeypatch.setattr("git_porcelain.log_grep", broken_git)
    vault.layout.history_status_path.write_text(HistoryStatus(state="auth", stopped_since=clock[0].isoformat()).to_json())
    clock[0] += HEALTH_TTL
    warnings = health.warnings()
    assert warnings[1:] == previous
    assert warnings[0].subject == "sync"
    assert "could not refresh job warnings" in caplog.text


@pytest.mark.parametrize(
    "counts",
    [{"read": 1, "remaining": 0}, {"read": 0, "remaining": 0}, {"read": 1, "remaining": 1}, {"read": 1, "remaining": 0, "blocked": 1}],
)
@pytest.mark.parametrize("transcript", [True, False])
def test_local_read_completion_requires_processed_work_and_no_remainder(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, counts: dict[str, int], transcript: bool
) -> None:
    clock = [_ARRIVED + timedelta(days=2)]
    health = _health(vault, monkeypatch, clock)
    (vault.layout.jobs_dir / "read.py").write_text("__a2kay_job__ = {'name': 'read-the-call'}\ndef run(ctx): return None\n")
    _pending(vault, path="call.md")
    (vault.layout.vault_root / "call.md").write_text(
        "---\nattachments:\n- name: call.txt\n  role: transcript\n---\n" if transcript else "---\ntitle: Harbor call\n---\n"
    )
    with RunHistoryStore.open(vault.layout.runs_db) as history:
        history.record(
            JobRunResult("read-the-call", "success", 1, result=counts), started_at=_ARRIVED + timedelta(hours=1), finished_at=clock[0]
        )
    warnings = [w for w in health.warnings() if w.subject == "read-the-call"]
    if transcript and counts == {"read": 1, "remaining": 0}:
        assert warnings == []
    else:
        assert warnings[0].subject == "read-the-call"
        if not transcript:
            assert "no transcript yet" in warnings[0].reason


@pytest.mark.parametrize("capable", [True, False])
def test_peer_issues_replace_local_waiting_warnings_and_are_not_republished(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, capable: bool
) -> None:
    health = _health(vault, monkeypatch, [_ARRIVED + timedelta(days=2)])
    if not capable:

        def unavailable(_self: object) -> bool:
            return False

        for adapter in ("claude_code_cli.ClaudeCodeCliAdapter", "codex_cli.CodexCliAdapter"):
            monkeypatch.setattr(f"any_llm.providers.{adapter}.available", unavailable)
    peer = StatusNote(
        server="harbor",
        issues=[
            StatusIssue(
                subject="write-call-minutes",
                code="repeated_failure",
                since=_ARRIVED,
                reason="Fictional provider failure",
                fix="repair provider",
            ),
            StatusIssue(subject="sync", code="sync_stopped", since=_ARRIVED, reason="merge conflict", fix="resolve"),
        ],
    )
    health.set_peers(peer.warnings())
    warnings = health.warnings()
    assert len(warnings) == 2
    assert all(w.message.startswith("on harbor:") for w in warnings)
    assert all(not w.code.startswith("peer:") for w in health.local_warnings())
    assert health.publishable_warnings() == []
    notices = JobNotices(health)
    line = notices.line("fictional-session")
    assert line is not None
    assert "on harbor: sync" in line
    assert notices.line("fictional-session") is None
    health.set_peers([])
    assert [w.code for w in health.warnings()] == ["overdue" if capable else "provider_refused"]


@pytest.mark.parametrize("previous_status", [None, "failed", "success"])
def test_provider_refusal_is_published_only_after_a_local_success(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, previous_status: str | None
) -> None:
    health = _health(vault, monkeypatch, [_ARRIVED + timedelta(days=2)])

    def unavailable(_self: object) -> bool:
        return False

    for adapter in ("claude_code_cli.ClaudeCodeCliAdapter", "codex_cli.CodexCliAdapter"):
        monkeypatch.setattr(f"any_llm.providers.{adapter}.available", unavailable)
    with RunHistoryStore.open(vault.layout.runs_db) as history:
        if previous_status is not None:
            history.record(JobRunResult("write-call-minutes", previous_status, 1), started_at=_ARRIVED, finished_at=_ARRIVED)
        for hour in range(1, 4):
            at = _ARRIVED + timedelta(hours=hour)
            history.record(JobRunResult("write-call-minutes", "failed", 1), started_at=at, finished_at=at)
        history.record(JobRunResult("other-job", "success", 1), started_at=_ARRIVED, finished_at=_ARRIVED)
    assert [w.code for w in health.local_warnings()] == ["provider_refused"]
    assert [w.code for w in health.publishable_warnings()] == (["provider_refused"] if previous_status == "success" else [])


@pytest.mark.parametrize("code", ["overdue", "budget_refused", "repeated_failure", "sync_stopped"])
def test_publication_selects_machine_issues_and_leaves_local_warnings_unchanged(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    health = _health(vault, monkeypatch, [_ARRIVED + timedelta(days=2)])
    if code == "budget_refused":
        vault.layout.registry_path.write_text("llm:\n  daily_attempt_limits:\n    write-call-minutes: 0\n")
    elif code == "repeated_failure":
        with RunHistoryStore.open(vault.layout.runs_db) as history:
            for _ in range(3):
                history.record(JobRunResult("write-call-minutes", "failed", 1), started_at=_ARRIVED, finished_at=_ARRIVED)
    elif code == "sync_stopped":
        _pending(vault, pending=False)
        vault.layout.history_status_path.write_text(HistoryStatus(state="auth", stopped_since=_ARRIVED.isoformat()).to_json())
    local = health.local_warnings()
    assert [w.code for w in local] == [code]
    assert health.publishable_warnings() == ([] if code == "overdue" else local)
    assert health.local_warnings() == local
