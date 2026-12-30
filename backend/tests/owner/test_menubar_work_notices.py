from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from a2kay.menubar.work_notices import WarningMonitor, new_warnings, notify_macos
from a2kay.wire.models.intro import JobWarning

if TYPE_CHECKING:
    from pathlib import Path


def _warning(subject: str = "harbor-job", code: str = "overdue", day: int = 1) -> JobWarning:
    return JobWarning(
        subject=subject,
        code=code,
        since=datetime(2026, 12, day, tzinfo=UTC),
        reason="waiting",
        fix="inspect job",
        message=f"{subject}: waiting; inspect job",
    )


@pytest.mark.parametrize(
    ("subject", "code", "day", "expected"),
    [("harbor-job", "overdue", 2, False), ("pier-job", "overdue", 1, True), ("harbor-job", "repeated_failure", 1, True)],
)
def test_identity_ignores_since(subject: str, code: str, day: int, expected: bool) -> None:
    warning = _warning(subject, code, day)
    assert new_warnings([warning, warning], {("harbor-job", "overdue")}) == ([warning] if expected else [])


def test_restart_and_clear_rearm(tmp_path: Path) -> None:
    current = [_warning(), _warning("peer:harbor-job", "peer:overdue")]
    sent: list[str] = []
    path = tmp_path / "notices.json"
    monitor = WarningMonitor(path, lambda: current, sent.append)
    monitor.poll()
    assert sent == [w.message for w in current]
    monitor = WarningMonitor(path, lambda: current, sent.append)
    current[0] = _warning(day=2)
    monitor.poll()
    assert len(sent) == 2
    assert monitor.lines == tuple(w.message for w in current)
    current.clear()
    monitor.poll()
    assert monitor.lines == ()
    monitor = WarningMonitor(path, lambda: [_warning()], sent.append)
    monitor.poll()
    assert len(sent) == 3


def test_failed_poll_preserves_seen_and_menu(tmp_path: Path) -> None:
    failed = False
    sent: list[str] = []

    def read() -> list[JobWarning]:
        if failed:
            raise TimeoutError
        return [_warning()]

    monitor = WarningMonitor(tmp_path / "notices.json", read, sent.append)
    monitor.poll()
    failed = True
    with pytest.raises(TimeoutError):
        monitor.poll()
    assert monitor.lines == (_warning().message,)
    failed = False
    monitor.poll()
    assert sent == [_warning().message]


def test_notification_text_is_an_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], str]] = []

    def run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert kwargs["text"] is True
        assert kwargs["check"] is True
        assert kwargs["timeout"] == pytest.approx(5.0)
        script = kwargs["input"]
        assert isinstance(script, str)
        calls.append((cmd, script))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", run)
    message = 'Harbor "job"\n\\ do shell script "unwanted"'
    notify_macos(message)
    cmd, script = calls[0]
    assert cmd == ["/usr/bin/osascript", "-", message]
    assert message not in script
    assert "item 1 of argv" in script


@pytest.mark.parametrize(
    "error", [OSError("unavailable"), subprocess.CalledProcessError(1, "osascript"), subprocess.TimeoutExpired("osascript", 5)]
)
def test_native_submission_failure_keeps_the_menu_usable(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    def run(*_args: object, **_kwargs: object) -> None:
        raise error

    monkeypatch.setattr(subprocess, "run", run)
    notify_macos("harbor-job: waiting")
    assert "notification failed" in caplog.text


def test_persistence_failure_prevents_delivery_until_it_can_be_recorded(tmp_path: Path) -> None:
    path = tmp_path / "state" / "notices.json"
    sent: list[str] = []
    monitor = WarningMonitor(path, lambda: [_warning()], sent.append)
    path.parent.write_text("blocked", encoding="utf-8")
    with pytest.raises(FileExistsError):
        monitor.poll()
    assert sent == []
    path.parent.unlink()
    monitor.poll()
    assert sent == [_warning().message]
