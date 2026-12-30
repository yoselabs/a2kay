from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from git_porcelain import Commit, GitError, Identity

from a2kay.core.typed_errors import VaultLockedError
from a2kay.routers.job_health import HEALTH_TTL, JobHealth, JobNotices
from a2kay.serve import conflict_lock_blocker
from a2kay.services.graph.store import Edge, Node
from a2kay.services.history.sync.lock import MergeLock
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
    return JobHealth(vault.layout, vault.graph, ontology=vault.ontology, now=lambda: clock[0])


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


@pytest.mark.parametrize("elapsed", [timedelta(0), timedelta(hours=4)])
@pytest.mark.parametrize("network", [False, True])
def test_failure_time_starts_at_the_failed_run_after_partial_successes(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, elapsed: timedelta, *, network: bool
) -> None:
    first = _ARRIVED.replace(hour=11, minute=37, second=59)
    health = _health(vault, monkeypatch, [first + elapsed])
    _pending(vault, pending=False)
    with RunHistoryStore.open(vault.layout.runs_db) as history:
        for hour, minute in ((9, 35), (10, 36)):
            at = _ARRIVED.replace(hour=hour, minute=minute)
            history.record(JobRunResult("write-call-minutes", "success", 1, result={"failed": 2}), started_at=at, finished_at=at)
        history.record(
            JobRunResult("write-call-minutes", "failed", 1, result={"network_outage": network}, error="Zephyr private endpoint"),
            started_at=first,
            finished_at=first,
        )
    warnings = health.warnings()
    if network and elapsed < timedelta(hours=4):
        assert warnings == []
    else:
        assert len(warnings) == 1
        assert warnings[0].since == first
        assert warnings[0].code == "repeated_failure"
        assert "Zephyr" not in warnings[0].message


@pytest.mark.parametrize("level", [0, 1, 2])
@pytest.mark.parametrize("frontmatter", ["title: Harbor", "<<<<<<< ours\nsensitivity: restricted\n=======\n>>>>>>> theirs"])
@pytest.mark.parametrize("inherited", [False, True])
def test_conflict_surfaces_only_name_positively_public_paths(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, level: int, frontmatter: str, inherited: bool
) -> None:
    health = _health(vault, monkeypatch, [_ARRIVED])
    path = "Projects/007-harbor/README.md"
    file = vault.layout.vault_root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f"---\n{frontmatter}\n---\n<<<<<<< ours\nMay\n=======\nJune\n>>>>>>> theirs\n")
    uri = "kay://entity/project/harbor"
    vault.graph.upsert_node(Node(uri=uri, type="project", id="harbor", path=path, sensitivity_own=0 if inherited else level))
    if inherited:
        parent = vault.layout.vault_root / "Projects" / "008-outer" / "README.md"
        parent.parent.mkdir(parents=True)
        parent.write_text("---\ntitle: Outer harbor\n---\n")
        vault.graph.upsert_node(
            Node(uri="kay://entity/project/outer", type="project", id="outer", path="Projects/008-outer/README.md", sensitivity_own=level)
        )
        vault.graph.upsert_edge(
            Edge(
                source_uri=uri,
                edge_type="contained_in",
                key="parent",
                text="outer",
                origin="frontmatter_ref",
                target_uri="kay://entity/project/outer",
            )
        )
    vault.graph.derive_sensitivity({}, everything=True)
    folder = vault.layout.vault_root / ".git"
    folder.mkdir(exist_ok=True)
    (folder / "MERGE_HEAD").write_text("fictional-merge")

    def git_dir(*_args: object) -> Path:
        return folder

    monkeypatch.setattr("git_porcelain.git_dir", git_dir)
    status = HistoryStatus(state="conflict", conflicted=(path, "unknown.md"), last_error="secret-project")
    vault.layout.history_status_path.write_text(status.to_json())
    warning = health.local_warnings()[0]
    lock = MergeLock(vault.layout.vault_root, vault.layout.history_status_path, graph=vault.graph, schemas=lambda: vault.ontology.schemas)
    with pytest.raises(VaultLockedError) as refused:
        lock.refuse("entity.read")
    stage = conflict_lock_blocker(lock)()
    assert stage is not None
    outputs = [warning.model_dump_json(), str(refused.value), str(refused.value.details), str(stage)]
    for output in outputs:
        assert (path in output) == (level == 0 and "<<<<<<<" not in frontmatter)
        assert "unknown.md" not in output
        assert "secret-project" not in output
    assert "2 file" in warning.reason


@pytest.mark.parametrize("reason_file", ["record-merge-owner", "record-merge-recovery-reason"])
def test_lock_reasons_are_operator_detail(vault: Vault, monkeypatch: pytest.MonkeyPatch, reason_file: str) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    folder = vault.layout.vault_root / ".git"
    folder.mkdir(exist_ok=True)
    (folder / "MERGE_HEAD").write_text("fictional-merge")
    (folder / reason_file).write_text("Projects/secret-dock/README.md needs edits")

    def git_dir(*_args: object) -> Path:
        return folder

    def unmerged(*_args: object, **_kwargs: object) -> list[str]:
        return ["Projects/secret-dock/README.md"]

    monkeypatch.setattr("git_porcelain.git_dir", git_dir)
    monkeypatch.setattr("git_porcelain.unmerged_paths", unmerged)
    lock = MergeLock(vault.layout.vault_root, graph=vault.graph, schemas=lambda: vault.ontology.schemas)
    assert "secret-dock" not in (lock.message() or "")
    with pytest.raises(VaultLockedError) as refused:
        lock.refuse("entity.read")
    assert "secret-dock" not in str(refused.value.details)


def test_warning_read_failures_do_not_log_exception_text(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    health = _health(vault, monkeypatch, [_ARRIVED])

    def unavailable(_now: datetime) -> list[object]:
        message = "Projects/secret-dock/README.md"
        raise ValueError(message)

    monkeypatch.setattr(health, "_jobs", unavailable)
    health.local_warnings()
    assert "could not refresh job warnings" in caplog.text
    assert "secret-dock" not in caplog.text


@pytest.mark.parametrize("failure", [OSError, GitError])
def test_unavailable_conflict_listing_still_refuses_without_error_text(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, failure: type[Exception]
) -> None:
    folder = vault.root / ".git"
    folder.mkdir(exist_ok=True)
    (folder / "MERGE_HEAD").write_text("fictional-merge")

    def git_dir(*_args: object) -> Path:
        return folder

    def unmerged(*_args: object, **_kwargs: object) -> list[str]:
        message = "Projects/secret-dock/README.md"
        raise failure(message)

    monkeypatch.setattr("git_porcelain.git_dir", git_dir)
    monkeypatch.setattr("git_porcelain.unmerged_paths", unmerged)
    lock = MergeLock(vault.root)
    assert "secret-dock" not in (lock.message() or "")
    with pytest.raises(VaultLockedError) as refused:
        lock.refuse("entity.read")
    assert refused.value.details == {"files": [], "file_count": None}
    assert "count unavailable" in str(refused.value)
    stage = conflict_lock_blocker(lock)()
    assert stage is not None
    assert "count unavailable" in stage.message
    assert not stage.files


@pytest.mark.parametrize(
    "error",
    [
        "Traceback (most recent call last):\n"
        '  File "<frozen runpy>", line 198, in _run_module_as_main\n'
        + '  File "fictional_job.py", line 12, in run\n' * 20
        + "RuntimeError: fictional provider refused completion\n\n",
        "RuntimeError: " + "fictional failure " * 100,
        "RuntimeError: Projects/secret-dock/README.md [[project/secret-dock]]",
        "\n\n",
    ],
)
def test_failure_reason_does_not_repeat_job_error_text(vault: Vault, monkeypatch: pytest.MonkeyPatch, error: str) -> None:
    clock = [_ARRIVED]
    health = _health(vault, monkeypatch, clock)
    with RunHistoryStore.open(vault.layout.runs_db) as history:
        for _ in range(3):
            history.record(JobRunResult("write-call-minutes", "failed", 1, error=error), started_at=clock[0], finished_at=clock[0])
    warning = health.warnings()[0]
    assert len(warning.reason) <= 300
    assert warning.reason.startswith("3 consecutive failures: ")
    assert "Traceback" not in warning.reason
    assert "runpy" not in warning.reason
    assert "\n" not in warning.reason
    assert "job reported failed or blocked work" in warning.reason
    assert "secret-dock" not in warning.model_dump_json()


@pytest.mark.parametrize(
    "case",
    [
        ("write-call-minutes:split", "", "conversation/2026-12-27_10-00-00Z", "write-call-minutes"),
        ("write-call-minutes:split", "one_call", "conversation/2026-12-27_10-00-00Z", None),
        ("write-call-minutes:split", "", "conversation/2026-12-28_10-00-00Z", None),
        ("read-the-call:match", "", "conversation/2026-12-27_10-00-00Z", None),
        ("read-the-call:match", "same", "conversation/2026-12-27_10-00-00Z", None),
        ("read-the-call:match", "", "conversation/2026-12-28_10-00-00Z", None),
        ("other-job:question", "", "conversation/2026-12-27_10-00-00Z", None),
    ],
)
def test_call_questions_hold_only_the_recorded_call_and_job_until_removed(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, case: tuple[str, str, str, str | None]
) -> None:
    asker, answer, target, held = case
    clock = [_ARRIVED + timedelta(days=2)]
    health = _health(vault, monkeypatch, clock)
    (vault.layout.jobs_dir / "read.py").write_text("__a2kay_job__ = {'name': 'read-the-call'}\ndef run(ctx): return None\n")
    ask_uri = "kay://entity/ask/1"
    vault.graph.upsert_node(Node(uri=ask_uri, type="ask", id="1", path="question.md", props=(("asked_by", asker),)))
    about = "conversation/2026-12-26_10-00-00Z" if asker == "read-the-call:match" else target
    (vault.layout.vault_root / "question.md").write_text(
        f"---\nasked_by: {asker}\nanswer: '{answer}'\nabout:\n- '[[{about}|Harbor call]]'\npayload:\n  key: '{target}@00:00:04'\n---\n"
    )
    expected = {"write-call-minutes", "read-the-call"} - {held}
    assert {w.subject for w in health.warnings()} == expected
    vault.graph.delete_node(ask_uri)
    clock[0] += HEALTH_TTL
    assert {w.subject for w in health.warnings()} == {"write-call-minutes", "read-the-call"}


def test_ask_cleanup_commit_does_not_clear_unread_calls(vault: Vault, monkeypatch: pytest.MonkeyPatch) -> None:
    health = _health(vault, monkeypatch, [_ARRIVED + timedelta(days=14)])
    (vault.layout.jobs_dir / "read.py").write_text("__a2kay_job__ = {'name': 'read-the-call'}\ndef run(ctx): return None\n")

    def cleanup(*args: object, **kwargs: object) -> list[Commit]:
        return [
            Commit(
                "fictional",
                _ARRIVED + timedelta(days=1),
                Identity("job:read-the-call", "job@a2kay.invalid"),
                "Cleanup",
                (("A2kay-Principal", "job:read-the-call"),),
                ("Asks/001-help.md", ".a2kay/retired-ids.json"),
            )
        ]

    monkeypatch.setattr("git_porcelain.log_grep", cleanup)
    assert "read-the-call" in {w.subject for w in health.warnings()}


@pytest.mark.parametrize("firmness", [None, "firm"])
def test_filed_call_arrival_clears_older_calls_but_not_newer_ones(
    vault: Vault, monkeypatch: pytest.MonkeyPatch, firmness: str | None
) -> None:
    clock = [_ARRIVED + timedelta(days=14)]
    health = _health(vault, monkeypatch, clock)
    (vault.layout.jobs_dir / "read.py").write_text("__a2kay_job__ = {'name': 'read-the-call'}\ndef run(ctx): return None\n")
    for day in (1, 2):
        vault.graph.upsert_node(
            Node(
                uri=f"kay://entity/conversation/call-{day}",
                type="conversation",
                id=f"call-{day}",
                props=(("medium", "call"), ("created", (_ARRIVED + timedelta(days=day)).isoformat()), ("started_at", _ARRIVED.isoformat())),
            )
        )
    task = "kay://entity/task/001-plan"
    vault.graph.upsert_node(Node(uri=task, type="task", id="001-plan", props=(("firmness", firmness),) if firmness else ()))
    vault.graph.upsert_edge(
        Edge(
            source_uri=task,
            edge_type="derived_from",
            key="call",
            text="call",
            origin="frontmatter_ref",
            target_uri="kay://entity/conversation/call-1",
        )
    )
    warning = next(w for w in health.warnings() if w.subject == "read-the-call")
    assert warning.since == (_ARRIVED + timedelta(days=2) if firmness else _ARRIVED)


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
    assert "Tasks/001-plan.md" not in warnings[0].message
    assert "1 file" in warnings[0].message
    assert warnings[0].since == clock[0]
    assert "a2kay sync" in warnings[0].fix
    unavailable[0] = True
    clock[0] += timedelta(days=2)
    refreshed = health.warnings()
    assert refreshed[0].code == "sync_stopped"
    assert refreshed[0].since == warnings[0].since
    assert "sync status unavailable" in refreshed[0].reason
    assert "Tasks/001-plan.md" not in refreshed[0].message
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
        assert len(warnings[0].reason) <= 300
        assert "PATH" not in warnings[0].reason
        assert "no server has completed it in a day" in warnings[0].reason
        assert "this server cannot run it" in warnings[0].reason
        assert "server that runs model jobs" in warnings[0].fix
        assert "daily limit and login" in warnings[0].fix
        assert "or set up" in warnings[0].fix
        assert "consecutive failures" not in warnings[0].message


@pytest.mark.parametrize("fault", ["registry", "sqlite", "graph"])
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
    vault.layout.history_status_path.write_text(HistoryStatus(state="auth", stopped_since=clock[0].isoformat()).to_json())
    clock[0] += HEALTH_TTL
    warnings = health.warnings()
    assert warnings[1:] == previous
    assert warnings[0].subject == "sync"
    assert "could not refresh job warnings" in caplog.text


@pytest.mark.parametrize(
    "counts",
    [
        {"read": 1, "remaining": 0},
        {"read": 0, "remaining": 0},
        {"read": 1, "remaining": 1},
        {"read": 1, "remaining": 0, "blocked": 1},
        {"read": 1, "remaining": 1, "deferred": 1},
    ],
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
