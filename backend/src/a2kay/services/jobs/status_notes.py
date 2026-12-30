from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime
from typing import TYPE_CHECKING

import git_porcelain as git
from pydantic import BaseModel, Field, field_validator

from a2kay.services.jobs.claimed_run import server_name
from a2kay.services.jobs.claims import GitClaims, SyncPointUnreachableError
from a2kay.wire.models.intro import JobWarning

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping
    from pathlib import Path
    from types import SimpleNamespace

log = logging.getLogger(__name__)
PREFIX = "refs/a2kay/status/"
POLL_SECONDS = 180.0
FORMAT_VERSION = 1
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

    @property
    def identities(self) -> set[tuple[str, str]]:
        return {issue.identity for issue in self.issues}

    def warnings(self) -> list[JobWarning]:
        return [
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


class StatusNotes:
    def __init__(self, vault: Path, server: str) -> None:
        self._vault, self._server = vault, server
        self._peers: dict[str, StatusNote] = {}
        self._error: str | None = None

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
        remote = GitClaims(self._vault).remote(ambient)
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
        self._error = None

    def _publish(self, remote: str, ambient: Mapping[str, str], local: StatusNote, token: str | None, previous: StatusNote | None) -> None:
        if (previous.identities if previous else set()) == local.identities and (
            previous is None or previous.format_version == local.format_version
        ):
            return
        replacement = None
        if local.issues:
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


def make_status_note_service(
    vault: Path,
    *,
    local: Callable[[], list[JobWarning]],
    receive: Callable[[list[JobWarning]], None],
    pending: Callable[[], int],
    affected: Callable[[], int] | None = None,
) -> Callable[[SimpleNamespace], Awaitable[None]]:
    async def service(_ctx: SimpleNamespace) -> None:
        name = server_name()
        notes = StatusNotes(vault, name)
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
                peers = await asyncio.to_thread(
                    notes.exchange, StatusNote(server=name, issues=issues, unpushed=pending(), format_version=FORMAT_VERSION)
                )
                receive([warning for peer in peers for warning in peer.warnings()])
            except (git.GitError, SyncPointUnreachableError, OSError, ValueError) as exc:
                notes.log_error(f"status notes unavailable: {type(exc).__name__}")
            await asyncio.sleep(POLL_SECONDS)

    return service
