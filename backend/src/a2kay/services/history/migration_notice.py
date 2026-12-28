from __future__ import annotations

from typing import TYPE_CHECKING

from atomic_io import atomic_write_text

if TYPE_CHECKING:
    from pathlib import Path

NOTICE_FILE = "migration-notice.txt"

SHORT_SHA = 8


def notice_path(status_path: Path) -> Path:
    return status_path.with_name(NOTICE_FILE)


def sentence(recorded: int | None, now: int, files: int, commit: str) -> str:
    before = "none" if recorded is None else recorded
    return f"migrated format {before} to {now}, {files} files, commit {commit[:SHORT_SHA]}"


def raise_notice(status_path: Path, text: str) -> None:
    path = notice_path(status_path)
    earlier = peek(status_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, f"{earlier}; {text}" if earlier else text)


def peek(status_path: Path) -> str | None:
    try:
        return notice_path(status_path).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def take(status_path: Path) -> str | None:
    text = peek(status_path)
    if text is not None:
        notice_path(status_path).unlink(missing_ok=True)
    return text


__all__ = ["NOTICE_FILE", "notice_path", "peek", "raise_notice", "sentence", "take"]
