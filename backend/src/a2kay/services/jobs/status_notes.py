from __future__ import annotations

import asyncio
import logging
import os
import socket
from datetime import UTC, datetime, timedelta
from shlex import quote
from typing import TYPE_CHECKING

import atomic_io
import git_porcelain as git
from pydantic import AwareDatetime, BaseModel, Field, field_validator

from a2kay.services.jobs.claims import GitClaims, SyncPointUnreachableError
from a2kay.wire.models.intro import JobWarning

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping
    from pathlib import Path
    from types import SimpleNamespace

log = logging.getLogger(__name__)
PREFIX = "refs/a2kay/status/"
POLL_SECONDS = 180.0
FORMAT_VERSION = 2
HEARTBEAT_INTERVAL = timedelta(hours=6)
SILENT_AFTER = timedelta(hours=36)
TIMEOUT = 15.0
IDENTITY = git.Identity("a2kay-status", "status@a2kay.invalid")


class StatusIssue(BaseModel):
    subject: str
    code: str
    since: datetime
    reason: str
    fix: str
    file_count: int | None = Field(default=None, ge=0)

    @field_validator("reason")
    @classmethod
    def safe_reason(cls, _value: str) -> str:
        return "work is stopped on this server"

    @field_validator("fix")
    @classmethod
    def safe_fix(cls, _value: str) -> str:
        return "the owner should inspect `a2kay admin history_status` or `a2kay admin job_status` on that server"

    @property
    def identity(self) -> tuple[str, str]:
        return self.subject, self.code


class StatusNote(BaseModel):
    format_version: int = 0
    server: str
    issues: list[StatusIssue] = Field(default_factory=list)
    unpushed: int = 0
    written_at: AwareDatetime | None = None

    @property
    def identities(self) -> set[tuple[str, str]]:
        return {issue.identity for issue in self.issues}

    def warnings(self, *, now: datetime | None = None, remote: str = "origin") -> list[JobWarning]:
        warnings = [
            JobWarning(
                subject=i.subject,
                code=f"peer:{self.server}:{i.code}",
                since=i.since,
                reason=i.reason + (f"; {i.file_count} file(s) affected" if i.file_count is not None else ""),
                fix=i.fix,
                message=f"on {self.server}: {i.subject} since {i.since.isoformat()}: {i.reason}"
                + (f"; {i.file_count} file(s) affected" if i.file_count is not None else "")
                + f"; {i.fix}"
                + (f"; {self.unpushed} changes waiting to sync" if i.subject == "sync" else ""),
            )
            for i in self.issues
        ]
        if (
            self.format_version == FORMAT_VERSION
            and self.written_at is not None
            and now is not None
            and now - self.written_at > SILENT_AFTER
        ):
            reason = f"{self.server} has been silent since {self.written_at.isoformat()}"
            ref = quote(PREFIX + self.server)
            fix = f"check that server; to retire it permanently, run `git push {quote(remote)} --delete {ref}` in the vault"
            warnings.append(
                JobWarning(
                    subject=self.server,
                    code=f"peer:{self.server}:silent",
                    since=self.written_at,
                    reason=reason,
                    fix=fix,
                    message=f"{reason}; {fix}",
                )
            )
        return warnings


class StatusNotes:
    def __init__(
        self,
        vault: Path,
        server: str,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        remote: Callable[[Mapping[str, str]], str | None] | None = None,
    ) -> None:
        self._vault, self._server = vault, server
        self.server = server
        self._now = now
        self._resolve_remote = remote if remote is not None else GitClaims(vault).remote
        self._peers: dict[str, StatusNote] = {}
        self._error: str | None = None
        self._remote = "origin"

    def warnings(self) -> list[JobWarning]:
        now = self._now() if self._error is None else None
        return [warning for peer in self._peers.values() for warning in peer.warnings(now=now, remote=self._remote)]

    def _run(self, ambient: Mapping[str, str], *args: str) -> str:
        return git.run_git(self._vault, *args, ambient=ambient, timeout=TIMEOUT)

    def _read(self, remote: str, ambient: Mapping[str, str], token: str) -> StatusNote:
        self._run(ambient, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "--refmap=", "--", remote, token)
        return StatusNote.model_validate_json(self._run(ambient, "show", "-s", "--format=%B", token, "--"))

    def exchange(self, local: StatusNote) -> list[StatusNote]:
        try:
            self._exchange(local, dict(os.environ))
        except (git.GitError, SyncPointUnreachableError, OSError, ValueError) as exc:
            self.log_error(f"status notes unavailable: {type(exc).__name__}")
        return list(self._peers.values())

    def _exchange(self, local: StatusNote, ambient: Mapping[str, str]) -> None:
        remote = self._resolve_remote(ambient)
        if remote is None:
            self.log_error("status notes: no vault remote, or history remote is off")
            return
        rows = self._run(ambient, "ls-remote", "--refs", "--", remote, PREFIX + "*")
        refs = {ref: token for token, ref in (row.split("\t", 1) for row in rows.splitlines())}
        own = PREFIX + self._server
        previous = self._read(remote, ambient, refs[own]) if own in refs else None
        self._publish(remote, ambient, local, refs.get(own), previous)
        peers = {}
        for ref, token in refs.items():
            if ref != own:
                note = self._read(remote, ambient, token)
                if ref != PREFIX + note.server:
                    msg = "status note disagrees with its server ref"
                    raise ValueError(msg)
                peers[ref] = note
        self._peers = peers
        self._remote = remote
        self._error = None

    def _publish(self, remote: str, ambient: Mapping[str, str], local: StatusNote, token: str | None, previous: StatusNote | None) -> None:
        now = self._now()
        if previous is not None and previous.identities == local.identities and previous.format_version == local.format_version:
            if previous.written_at is not None and now - previous.written_at < HEARTBEAT_INTERVAL:
                return
            local = previous
        local = local.model_copy(update={"written_at": now})
        replacement = git.empty_commit(
            self._vault, local.model_dump_json(), ambient=ambient, author=IDENTITY, committer=IDENTITY, timeout=TIMEOUT
        )
        result = git.push_refs(
            self._vault, remote, [git.RefLease(PREFIX + self._server, replacement, token)], ambient=ambient, timeout=TIMEOUT
        )
        if not isinstance(result[0], git.RefTaken):
            msg = "status ref changed while publishing"
            raise SyncPointUnreachableError(msg)

    def log_error(self, message: str) -> None:
        if self._error is None:
            log.warning("%s", message)
        self._error = message


def status_server_name(config_root: Path, *, hostname: Callable[[], str] = socket.gethostname) -> str:
    explicit = os.environ.get("A2KAY_SERVER", "").strip()
    if explicit:
        return explicit
    path = config_root / "a2kay" / "status-server"
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        try:
            atomic_io.write_new_text(path, hostname())
        except FileExistsError:
            pass
        return path.read_text(encoding="utf-8").strip()


def make_status_note_service(
    notes: StatusNotes,
    *,
    local: Callable[[], list[JobWarning]],
    receive: Callable[[list[JobWarning]], None],
    pending: Callable[[], int],
    affected: Callable[[], int] | None = None,
) -> Callable[[SimpleNamespace], Awaitable[None]]:
    async def service(_ctx: SimpleNamespace) -> None:
        name = notes.server
        while True:
            try:
                warnings = await asyncio.to_thread(local)
                count = await asyncio.to_thread(affected) if affected is not None else None
                issues = [
                    StatusIssue(
                        subject=w.subject,
                        code=w.code,
                        since=w.since,
                        reason=w.reason,
                        fix=w.fix,
                        file_count=count if w.subject == "sync" else None,
                    )
                    for w in warnings
                ]
                await asyncio.to_thread(
                    notes.exchange, StatusNote(server=name, issues=issues, unpushed=pending(), format_version=FORMAT_VERSION)
                )
            except (git.GitError, SyncPointUnreachableError, OSError, ValueError) as exc:
                notes.log_error(f"status notes unavailable: {type(exc).__name__}")
            receive(notes.warnings())
            await asyncio.sleep(POLL_SECONDS)

    return service
