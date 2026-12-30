from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime
from typing import TYPE_CHECKING

import git_porcelain as git
from pydantic import BaseModel, Field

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
REASON_LIMIT = 300
TIMEOUT = 15.0
IDENTITY = git.Identity("a2kay-status", "status@a2kay.invalid")


class StatusIssue(BaseModel):
    subject: str
    code: str
    since: datetime
    reason: str
    fix: str

    @property
    def identity(self) -> tuple[str, str]:
        return self.subject, self.code


class StatusNote(BaseModel):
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
                reason=i.reason,
                fix=i.fix,
                message=f"on {self.server}: {i.subject} since {i.since.isoformat()}: {i.reason}; {i.fix}"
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
        except (git.GitError, SyncPointUnreachableError, OSError, TimeoutError, ValueError) as exc:
            self.log_error(f"status notes unavailable: {exc}")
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
        if (previous.identities if previous else set()) == local.identities:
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
    vault: Path, *, local: Callable[[], list[JobWarning]], receive: Callable[[list[JobWarning]], None], pending: Callable[[], int]
) -> Callable[[SimpleNamespace], Awaitable[None]]:
    async def service(_ctx: SimpleNamespace) -> None:
        name = server_name()
        notes = StatusNotes(vault, name)
        while True:
            try:
                warnings = await asyncio.to_thread(local)
                issues = [
                    StatusIssue(subject=w.subject, code=w.code, since=w.since, reason=w.reason[:REASON_LIMIT], fix=w.fix) for w in warnings
                ]
                peers = await asyncio.to_thread(notes.exchange, StatusNote(server=name, issues=issues, unpushed=pending()))
                receive([warning for peer in peers for warning in peer.warnings()])
            except (git.GitError, SyncPointUnreachableError, OSError, TimeoutError, ValueError) as exc:
                notes.log_error(str(exc))
            await asyncio.sleep(POLL_SECONDS)

    return service
