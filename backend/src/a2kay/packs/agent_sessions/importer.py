"""One import run: a conversation entity for each human-started session that is already archived.

A session a person started (an ``entrypoint`` of ``cli``, ``claude-desktop``, ``vscode`` or ``jetbrains``, with a typed turn)
becomes one ``conversation``: medium chat, thread = the session id, id = the instant of its first typed turn, body = the
readable projection, ``records`` = one entry per archived snapshot (``stored: false``, a ``locator`` and the snapshot's sha256).
A session a program drove (``sdk-py``, ``sdk-cli``) becomes nothing: the archive keeps it, and a rule can promote it later.
A session that grew is the same conversation updated with a span that contains the old one, never a second one.

The ledger is the archive's ``any-work`` table, rows ``import:<session id>@<fingerprint>``; only a session whose archive row is
done is queued, so the locator it files always names an object that exists.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol, cast

from any_work import Failure, Item, Kind, State, Status, Work

from a2kay.packs.agent_sessions.archive import archive_key
from a2kay.packs.agent_sessions.codex import peek_originator, read_codex
from a2kay.packs.agent_sessions.config import PackCtx, locator_for
from a2kay.packs.agent_sessions.markers import latest_marker, snapshot_key
from a2kay.packs.agent_sessions.projection import PROJECTION_VERSION, first_typed, quote_links, render
from a2kay.packs.agent_sessions.projects import project_for
from a2kay.packs.agent_sessions.transcript import HUMAN_ENTRYPOINTS, peek_entrypoint, read_transcript

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from any_objectstore import ObjectStore

    from a2kay.packs.agent_sessions.config import ArchiveConfig
    from a2kay.packs.agent_sessions.discover import Session
    from a2kay.packs.agent_sessions.transcript import Transcript


class _HeldMeta(Protocol):
    @property
    def version(self) -> str: ...


class Held(Protocol):
    """The slice of a read conversation the importer uses."""

    @property
    def ref(self) -> str: ...
    @property
    def fields(self) -> Mapping[str, object]: ...
    @property
    def meta(self) -> _HeldMeta: ...
    @property
    def body(self) -> str: ...


class ImportCtx(PackCtx, Protocol):
    """The slice of a job's ``ctx`` the import writes through (the pack names it rather than import the runtime's ``JobCtx``)."""

    def read(self, *, ref: str, section: str | None = ...) -> Held: ...
    def create(self, **kwargs: object) -> object: ...
    def update(self, **kwargs: object) -> object: ...


_KIND = "conversation"
_MAX_CONSECUTIVE_FAILURES = 5
_RECORD_BY = "archive-agent-sessions"
_SUFFIXES = 20  # two sessions that start in the same second: the id takes `-2`, `-3`, ...


class ImportAbortedError(RuntimeError):
    """The vault refused several sessions in a row."""


@dataclass
class ImportReport:
    scanned: int = 0
    waiting: int = 0  # not archived yet; they are queued by a later run
    already_imported: int = 0
    rewritten: int = 0  # filed by an older projection: body replaced, records untouched
    imported: int = 0
    updated: int = 0
    machine: int = 0  # driven by a program: archived, no conversation
    failed: int = 0
    remaining: int = 0
    unmapped: dict[str, int] = field(default_factory=dict[str, int])  # working folder -> sessions of a human start no project claims

    def count(self, outcome: str) -> None:
        match outcome:
            case "imported":
                self.imported += 1
            case "updated":
                self.updated += 1
            case "rewritten":
                self.rewritten += 1
            case "machine":
                self.machine += 1
            case _:
                self.already_imported += 1


def import_key(session: Session) -> str:
    """The ledger row of one session state under the current projection: a new projection makes every row pending again.

    Only a session's latest state is ever queued, so one updated twice between runs is still one row of work.
    """
    return f"import:{archive_key(session)}~{PROJECTION_VERSION}"


def run_import(sessions: list[Session], *, ctx: ImportCtx, store: ObjectStore, config: ArchiveConfig, state_dir: Path) -> ImportReport:
    """Import up to ``config.import_batch`` sessions, newest first. Safe to repeat and to kill."""
    assert config.store is not None  # noqa: S101 - the job returns "skipped" before this when no store is configured
    state_dir.mkdir(parents=True, exist_ok=True)
    work = Work(state_dir / "work.db", state_dir / "leases")
    by_key: dict[str, Session] = {}
    report = ImportReport(scanned=len(sessions))
    for session in sessions:
        archived = work.state(archive_key(session))
        if archived is None or archived.state is not State.DONE:
            report.waiting += 1
            continue
        by_key[import_key(session)] = session
    enqueued = work.enqueue(Item(k, kind=_KIND, payload={"session": s.key}, priority=-int(s.mtime)) for k, s in by_key.items())
    report.already_imported = enqueued.states.get("done", 0)
    attempted = streak = 0
    while attempted < config.import_batch and (claimed := work.claim(_KIND)) is not None:
        session = by_key.get(claimed.key)
        if session is None:
            claimed.finish(Failure(Kind.PERMANENT, "superseded or gone since it was queued"))
            continue
        attempted += 1
        with claimed:
            try:
                outcome = _import_one(ctx, store, config, session, report)
            except Exception as exc:  # one session's refusal is its row's failure; the streak guard stops a dead vault
                claimed.finish(Failure(Kind.TRANSIENT, f"{type(exc).__name__}: {exc}"))
                report.failed += 1
                streak += 1
                if streak >= _MAX_CONSECUTIVE_FAILURES:
                    msg = f"{streak} sessions in a row failed; last: {type(exc).__name__}: {exc}"
                    raise ImportAbortedError(msg) from exc
                continue
            streak = 0
            claimed.finish()
            report.count(outcome)
    report.remaining = work.progress().by_kind.get(_KIND, {}).get(Status.PENDING, 0)
    return report


def _import_one(ctx: ImportCtx, store: ObjectStore, config: ArchiveConfig, session: Session, report: ImportReport) -> str:
    """Make or update this session's conversation; returns the report counter it adds to."""
    transcript_file = session.files[0]
    peek, read = (peek_originator, read_codex) if session.source == "codex" else (peek_entrypoint, read_transcript)
    if peek(transcript_file.path) not in HUMAN_ENTRYPOINTS:
        return "machine"
    transcript = read(transcript_file.path)
    if not transcript.human_started:
        return "machine"
    marker = latest_marker(store, session.key)
    if marker is None:
        msg = f"session {session.key} is marked archived but has no snapshot marker in the store"
        raise LookupError(msg)
    assert config.store is not None  # noqa: S101
    locator = locator_for(config.store, snapshot_key(marker.snapshot))
    project = project_for(config.projects, transcript.cwd, local=session.machine is None)
    if config.projects and project is None:
        report.unmapped[transcript.cwd or "(no folder)"] = report.unmapped.get(transcript.cwd or "(no folder)", 0) + 1
    return _file(ctx, session, transcript, sha=marker.snapshot, locator=locator, project=project)


def _file(ctx: ImportCtx, session: Session, transcript: Transcript, *, sha: str, locator: str, project: str | None) -> str:
    started = _instant(transcript.first_human_at)
    channel = _channel(session, transcript)
    member = session.files[0].arcname
    body = render(transcript, channel=channel, locator=locator, member=member)
    record: dict[str, object] = {
        "file": f"{sha}.tar.zst",
        "kind": "chat",
        "stored": False,
        "locator": locator,
        "sha256": sha,
        "produced_by": _RECORD_BY,
    }
    ended = _iso(transcript.last_at or transcript.first_human_at)
    stem = started.strftime("%Y-%m-%d_%H-%M-%S") + "Z"
    for n in range(1, _SUFFIXES + 1):
        ref = f"conversation/{stem}" + ("" if n == 1 else f"-{n}")
        held = _read(ctx, ref)
        if held is None:
            fields: dict[str, object] = {
                "medium": "chat",
                "channel": channel,
                "thread": session.id,
                "started_at": _iso(transcript.first_human_at),
                "ended_at": ended,
                "tz": "UTC",
                "records": [record],
                "trust": "low",
            }
            if project:
                fields["projects"] = [f"[[{project}]]"]
            id_ = ref.split("/", 1)[1]
            ctx.create(type_="conversation", id_=id_, title=_title(session, transcript, id_), fields=fields, body=body)
            return "imported"
        if held.fields.get("thread") == session.id:
            return _update(ctx, held, record, ended, body)
    msg = f"{_SUFFIXES} conversations already start at {stem}"
    raise LookupError(msg)


def _channel(session: Session, transcript: Transcript) -> str:
    if session.source == "codex":
        return "Codex"
    return "Claude Desktop" if transcript.entrypoint == "claude-desktop" else "Claude Code"


def _update(ctx: ImportCtx, held: Held, record: dict[str, object], ended: str, body: str) -> str:
    """The same conversation, fuller: its span contains the old one, its records keep every earlier snapshot."""
    records = [dict(r) for r in cast("list[dict[str, object]]", held.fields.get("records") or [])]
    if any(r.get("sha256") == record["sha256"] for r in records):
        if held.body.strip() == body.strip():
            return "already_imported"
        ctx.update(ref=held.ref, version=held.meta.version, body=body)  # an older projection's body; the records are right
        return "rewritten"
    kept_end = str(held.fields.get("ended_at") or "")
    fields = {
        "started_at": held.fields.get("started_at"),
        "ended_at": max(ended, kept_end) if kept_end else ended,
        "records": [*records, record],
    }
    ctx.update(ref=held.ref, version=held.meta.version, fields=fields, body=body)
    return "updated"


def _read(ctx: ImportCtx, ref: str) -> Held | None:
    try:
        # A body past 12 KB reads as a lead and an outline; its `~part` version would refuse the whole new body.
        return ctx.read(ref=ref, section="*")
    except Exception as exc:
        if getattr(exc, "code", None) == "not_found":
            return None
        raise


def _title(session: Session, transcript: Transcript, stem: str) -> str:
    """The person's first typed words (not injected hook text), plus the start time: the vault refuses two equal titles."""
    turn = first_typed(transcript)
    first = turn.text if turn else session.id
    line = quote_links(" ".join(first.split())).replace("|", "/")  # a title is plain text
    line = line if len(line) <= 80 else line[:77].rstrip() + "..."
    return f"{line} ({stem})"


def _instant(stamp: str | None) -> datetime:
    return datetime.fromisoformat(stamp or "").astimezone(UTC)


def _iso(stamp: str | None) -> str:
    return _instant(stamp).strftime("%Y-%m-%dT%H:%M:%S") + "Z"
