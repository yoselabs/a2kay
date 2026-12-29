from __future__ import annotations

import hashlib
import io
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, cast

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.typed_errors import (
    A2KayError,
    ConsentDeclinedError,
    IdExistsError,
    InvalidArgumentError,
    NotFoundError,
    PrivateWithheldError,
    RestrictedError,
)
from a2kay.services.graph.store_schema import ATTACHMENT_SHA
from a2kay.wire.models import Attach

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.jobsdk import JobCtx
    from a2kay.wire.models import EntityRead

__a2kay_job__: dict[str, object] = {
    "name": "import-calls",
    "claim": False,
    "kinds": ["conversation"],
    "schedule": "5m",
    "timeout_seconds": 600,
}

CALLS_ENV = "A2KAY_CALLS_DIR"
_KIND = "conversation"
_FORMAT_VERSIONS = (2, 3, 4, 5)
_UNSUPPORTED = "unsupported_transcript_version"
_DEFAULT_SPEAKERS = (("me", "microphone"), ("others", "system audio"))
_PAGE = 500

IMPORTED, UNCHANGED, CHANGED, RETRANSCRIBED, SKIPPED, FAILED = "imported", "unchanged", "changed", "retranscribed", "skipped", "failed"
WAITING = "waiting"


class UnreadableRecording(ValueError):  # noqa: N818
    pass


class UnsupportedVersion(UnreadableRecording):
    def __init__(self, version: object) -> None:
        self.version = version
        names = ", ".join(map(str, _FORMAT_VERSIONS[:-1])) + f" and {_FORMAT_VERSIONS[-1]}"
        super().__init__(f"transcript_version is {version!r}; only {names} are read")


class Recording(NamedTuple):
    session_id: str
    started_at: datetime
    duration_sec: int | None
    mic: str | None
    system: str | None
    calendar: tuple[tuple[str, float, float], ...]
    transcriber: str | None
    transcriber_runtime: str | None
    transcribed_at: str | None
    status: str
    failure_reason: str | None = None
    version: int = 2
    speakers: tuple[tuple[str, str], ...] = _DEFAULT_SPEAKERS
    named: tuple[tuple[str, str], ...] = ()

    @property
    def id(self) -> str:
        return self.started_at.strftime("%Y-%m-%d_%H-%M-%SZ")


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _instant(value: object) -> datetime:
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.strip())
        except ValueError:
            msg = f"recorded_at {value!r} is not an ISO 8601 instant"
            raise UnreadableRecording(msg) from None
    else:
        msg = "recorded_at is missing"
        raise UnreadableRecording(msg)
    return moment.astimezone(UTC) if moment.tzinfo else moment.replace(tzinfo=UTC)


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def front_matter(text: str) -> dict[str, object]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        msg = "no YAML front matter (the file does not start with ---)"
        raise UnreadableRecording(msg)
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        msg = "the YAML front matter is never closed"
        raise UnreadableRecording(msg) from None
    try:
        loaded = YAML(typ="safe").load(io.StringIO("\n".join(lines[1:end])))
    except YAMLError as exc:
        msg = f"the front matter is not valid YAML ({type(exc).__name__})"
        raise UnreadableRecording(msg) from None
    if not isinstance(loaded, dict):
        msg = "the front matter is not a mapping"
        raise UnreadableRecording(msg)
    return {str(k): v for k, v in cast("dict[object, object]", loaded).items()}


def parse_recording(text: str) -> Recording:
    meta = front_matter(text)
    if meta.get("kind") != "call":
        msg = f"kind is {meta.get('kind')!r}, not 'call'"
        raise UnreadableRecording(msg)
    if meta.get("transcript_version") not in _FORMAT_VERSIONS:
        raise UnsupportedVersion(meta.get("transcript_version"))
    started = _instant(meta.get("recorded_at"))
    audio = meta.get("audio") if isinstance(meta.get("audio"), dict) else {}
    duration = _number(audio.get("duration_sec"))
    entries: list[tuple[str, float, float]] = []
    calendar = meta.get("calendar")
    listed: list[object] = calendar if isinstance(calendar, list) else []
    for entry in listed:
        title = _text(entry.get("title")) if isinstance(entry, dict) else None
        begin = _number(entry.get("scheduled_start_sec")) if isinstance(entry, dict) else None
        end = _number(entry.get("scheduled_end_sec")) if isinstance(entry, dict) else None
        if title is not None and begin is not None and end is not None:
            entries.append((title, begin, end))
    return Recording(
        session_id=_text(meta.get("session_id")) or started.strftime("%Y-%m-%d_%H-%M-%SZ"),
        started_at=started,
        duration_sec=None if duration is None else round(duration),
        mic=_text(audio.get("mic")),
        system=_text(audio.get("system")),
        calendar=tuple(entries),
        transcriber=_text(meta.get("transcriber")),
        transcriber_runtime=_text(meta.get("transcriber_runtime")),
        transcribed_at=_text(meta.get("transcribed_at")),
        status=_text(meta.get("status")) or "ok",
        failure_reason=_text(meta.get("failure_reason")),
        version=int(meta["transcript_version"]),
        speakers=_tracks(meta.get("speakers")),
        named=_named(meta.get("people"), meta.get("people_source"), int(meta["transcript_version"])),
    )


def _named(raw: object, source: object = None, version: int = 4) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw, dict):
        return ()
    origin: dict[object, object] = cast("dict[object, object]", source) if isinstance(source, dict) else {}
    found = ((str(track), _text(name)) for track, name in cast("dict[object, object]", raw).items())
    return tuple(
        (track, name)
        for track, name in found
        if name is not None and track not in ("me", "others") and (version < 5 or _text(origin.get(track)) == "calendar")
    )


def _tracks(raw: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw, dict) or not raw:
        return _DEFAULT_SPEAKERS
    tracks: list[tuple[str, str]] = []
    for label in cast("dict[object, object]", raw):
        name = str(label)
        if name == "me":
            tracks.append((name, "microphone"))
        elif name == "others":
            tracks.append((name, "system audio"))
        else:
            tracks.append((name, "system audio, a diarized track of others"))
    return tuple(tracks)


_LINK_MARKUP = re.compile(r"\[\[|\]\]|\]\(|[|\[\]]")


def _plain(title: str) -> str:
    return " ".join(_LINK_MARKUP.sub(" ", title).split())


def covering_event(recording: Recording) -> str | None:
    span_end = float(recording.duration_sec or 0)
    best: tuple[float, str] | None = None
    for title, begin, end in recording.calendar:
        overlap = max(0.0, min(end, span_end) - max(begin, 0.0))
        if best is None or overlap > best[0]:
            best = (overlap, title)
    return None if best is None else best[1]


def event_during(calendar: tuple[tuple[str, float, float], ...], begin: float, end: float) -> str | None:
    overlaps = sorted(((min(stop, end) - max(start, begin), title) for title, start, stop in calendar), reverse=True)
    overlaps = [pair for pair in overlaps if pair[0] > 0]
    if not overlaps or (len(overlaps) > 1 and overlaps[0][0] == overlaps[1][0]):
        return None
    return _plain(overlaps[0][1])


def _clock(seconds: float) -> str:
    sign = "-" if seconds < 0 else ""
    whole = int(abs(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{sign}{hours}:{minutes:02d}:{secs:02d}" if hours else f"{sign}{minutes:02d}:{secs:02d}"


def _title(recording: Recording) -> str:
    stamp = recording.started_at.strftime("%Y-%m-%d %H:%M:%SZ")
    event = covering_event(recording)
    return f"{_plain(event) if event else 'Call'}, {stamp}"


def _body(recording: Recording) -> str:
    event = covering_event(recording)
    changed = event is not None and _plain(event) != event
    if len(recording.calendar) < 2 and not changed:
        return ""
    lines = [
        f"- {f'`{title}`' if _plain(title) != title else title}, {_clock(begin)} to {_clock(end)}"
        for title, begin, end in recording.calendar
    ]
    head = "Scheduled during this recording (from the calendar, not observed):"
    return f"## Calendar\n{head}\n" + "\n".join(lines) + "\n"


def _fields(recording: Recording, name: str, owner: str | None = None, people: Mapping[str, str] | None = None) -> dict[str, object]:
    produced_by = " ".join(
        part for part in (recording.transcriber, f"({recording.transcriber_runtime})" if recording.transcriber_runtime else None) if part
    )
    transcript: dict[str, object] = {"file": name, "kind": "transcript"}
    if produced_by:
        transcript["produced_by"] = produced_by
    if recording.transcribed_at:
        transcript["produced_at"] = recording.transcribed_at
    audio = [{"file": f, "kind": "audio", "stored": False} for f in (recording.mic, recording.system) if f]
    named = {track: people.get(who.casefold()) for track, who in recording.named} if people else {}
    fields: dict[str, object] = {
        "medium": "call",
        "started_at": recording.started_at.isoformat().replace("+00:00", "Z"),
        "tz": "UTC",
        "records": [*audio, transcript],
        "speakers": [
            {
                "label": label,
                "basis": basis,
                **({"person": f"[[{owner}]]"} if owner and label == "me" else {}),
                **({"person": f"[[{named[label]}]]"} if named.get(label) else {}),
            }
            for label, basis in recording.speakers
        ],
        "minutes": "pending",
        "attribution": "pending",
        "trust": "low",
    }
    if recording.duration_sec is not None:
        fields["duration_sec"] = recording.duration_sec
    if (event := covering_event(recording)) is not None:
        fields["event_title"] = _plain(event)
    return fields


def _held(ctx: JobCtx, ref: str) -> EntityRead | None:
    try:
        return ctx.read(ref=ref)
    except NotFoundError:
        return None


def _attach_beside(ctx: JobCtx, held: EntityRead, recording: Recording, path: Path, digest: str) -> None:
    name = f"{recording.id}.v{recording.version}.md"
    if name in {a.name for a in held.meta.attachments}:
        name = f"{recording.id}.v{recording.version}.{digest}.md"
    records = [dict(r) for r in cast("list[dict[str, object]]", held.fields.get("records") or [])]
    fresh = cast("list[dict[str, object]]", _fields(recording, name)["records"])[-1]
    speakers = [dict(s) for s in cast("list[dict[str, object]]", held.fields.get("speakers") or [])]
    seen = {str(s.get("label")) for s in speakers}
    speakers += [{"label": label, "basis": basis} for label, basis in recording.speakers if label not in seen]
    ctx.update(
        ref=held.ref,
        version=held.meta.version,
        fields={"records": [*records, fresh], "speakers": speakers},
        attach=Attach(local_file=str(path), name=name, role="transcript"),
    )


def _refusal(exc: A2KayError) -> dict[str, str]:
    if isinstance(exc, IdExistsError) and "belonged to a deleted entity" in str(exc):
        return {"outcome": SKIPPED, "reason": "id was deleted by the owner"}
    if isinstance(exc, PrivateWithheldError | RestrictedError | ConsentDeclinedError):
        return {"outcome": SKIPPED, "reason": "private or restricted, needs the owner"}
    return {"outcome": FAILED, "reason": str(exc)}


def _on_file(ctx: JobCtx, held: EntityRead, recording: Recording, path: Path, digest: str, *, attach_new: bool) -> dict[str, object]:
    filed = [r.get("sha256") for r in cast("list[dict[str, object]]", held.fields.get("records") or [])]
    if digest in [a.sha256 for a in held.meta.attachments if a.sha256] or digest in filed:
        return {"outcome": UNCHANGED}
    if attach_new:
        _attach_beside(ctx, held, recording, path, digest)
        return {"outcome": RETRANSCRIBED, "sha256": digest}
    return {"outcome": CHANGED, "sha256": digest, "reason": "the transcript differs from the one on file; not overwritten"}


def owner_person(ctx: JobCtx) -> str | None:
    try:
        profile = ctx.read(ref="profile/me")
    except NotFoundError:
        return None
    names = {n.casefold() for n in (_text(profile.title), _text(profile.fields.get("legal_name"))) if n}
    persons = _persons(ctx)
    found = list(dict.fromkeys(ref for name in names for ref in persons.get(name, ())))
    return found[0] if len(found) == 1 else None


def _persons(ctx: JobCtx) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    cursor: str | None = None
    while True:
        page = ctx.graph.query(type_="person", limit=200, cursor=cursor)
        for row in page.items:
            found.setdefault((row.title or "").strip().casefold(), []).append(row.ref)
        cursor = page.next_cursor
        if not cursor:
            return found


def unique_people(ctx: JobCtx) -> dict[str, str]:
    return {title: refs[0] for title, refs in _persons(ctx).items() if len(refs) == 1}


def indexed_hashes(ctx: JobCtx) -> dict[str, frozenset[str]]:
    found: dict[str, frozenset[str]] = {}
    cursor: str | None = None
    while True:
        page = ctx.graph.query(type_=_KIND, rows="compact", fields=[ATTACHMENT_SHA], limit=_PAGE, cursor=cursor)
        for row in page.items:
            held = (row.fields or {}).get(ATTACHMENT_SHA)
            found[row.ref] = frozenset([held] if isinstance(held, str) else held or [])
        cursor = page.next_cursor
        if not cursor:
            return found


def import_call(
    ctx: JobCtx,
    path: Path,
    *,
    folder: Path | None = None,
    attach_new: bool = False,
    owner: str | None = None,
    allow_new: bool = True,
    indexed: Mapping[str, frozenset[str]] | None = None,
    people: Mapping[str, str] | None = None,
) -> dict[str, object]:
    shown = str(path.relative_to(folder)) if folder is not None and path.is_relative_to(folder) else path.name
    row: dict[str, object] = {"file": shown}
    try:
        data = path.read_bytes()
        recording = parse_recording(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, UnreadableRecording) as exc:
        cause = {"cause": _UNSUPPORTED, "transcript_version": exc.version} if isinstance(exc, UnsupportedVersion) else {}
        return {**row, "outcome": FAILED, "reason": str(exc) or type(exc).__name__, **cause}
    if recording.status != "ok":
        detail = f" ({recording.failure_reason})" if recording.failure_reason else ""
        return {**row, "outcome": SKIPPED, "source_status": recording.status, "reason": f"status {recording.status}{detail}"}

    digest = hashlib.sha256(data).hexdigest()
    ref = f"{_KIND}/{recording.id}"
    row["ref"] = ref
    known = indexed is not None and digest in indexed.get(ref, ())
    try:
        held = None if known else _held(ctx, ref)
        if known or held is not None:
            settled = {"outcome": UNCHANGED} if held is None else _on_file(ctx, held, recording, path, digest, attach_new=attach_new)
            return {**row, **settled}
        if not allow_new:
            return {**row, "outcome": WAITING, "reason": "max_imports reached; not imported"}
        created = ctx.create(
            type_=_KIND,
            id_=recording.id,
            title=_title(recording),
            fields=_fields(recording, path.name, owner, people),
            body=_body(recording),
            attach=Attach(local_file=str(path), name=path.name, role="transcript"),
        )
    except A2KayError as exc:
        return {**row, **_refusal(exc)}
    row["outcome"] = IMPORTED
    if created.warnings:
        row["warnings"] = list(created.warnings)
    return row


def recordings(folder: Path) -> list[Path]:
    found = [p for p in folder.rglob("*.md") if not any(part.startswith(".") for part in p.relative_to(folder).parts)]
    return sorted(found, key=lambda p: str(p.relative_to(folder)))


def calls_folder(args: dict[str, object]) -> Path | None:
    given = _text(args.get("folder")) or _text(os.environ.get(CALLS_ENV))
    if given is None:
        return None
    folder = Path(given).expanduser()
    if not folder.is_dir():
        msg = f"calls folder {folder} does not exist (or is not a folder); check {CALLS_ENV} or the folder argument"
        raise InvalidArgumentError(msg, details={"argument": "folder", "value": str(folder)})
    return folder


def run(ctx: JobCtx, args: dict[str, object]) -> dict[str, object]:
    folder = calls_folder(args)
    if folder is None:
        return {"imported": 0, "not_configured": f"no calls folder is configured: set {CALLS_ENV}, or pass the job argument folder"}
    attach, budget = args.get("retranscribed") == "attach", args.get("limit")
    if budget is not None and (isinstance(budget, bool) or not isinstance(budget, int) or budget < 0):
        msg = "limit is a whole number of re-transcriptions to attach, 0 or more"
        raise InvalidArgumentError(msg, details={"argument": "limit"})
    max_imports = args.get("max_imports")
    if max_imports is not None and (isinstance(max_imports, bool) or not isinstance(max_imports, int) or max_imports < 0):
        msg = "max_imports is a whole number of new conversations to import, 0 or more"
        raise InvalidArgumentError(msg, details={"argument": "max_imports"})
    results: list[dict[str, object]] = []
    owner = owner_person(ctx)
    indexed = indexed_hashes(ctx)
    people = unique_people(ctx)
    for path in recordings(folder):
        row = import_call(
            ctx,
            path,
            folder=folder,
            attach_new=attach and (budget is None or budget > 0),
            owner=owner,
            allow_new=max_imports is None or max_imports > 0,
            indexed=indexed,
            people=people,
        )
        if row["outcome"] == IMPORTED and max_imports is not None:
            max_imports -= 1
        if row["outcome"] == RETRANSCRIBED and budget is not None:
            budget -= 1
        results.append(row)
    names = (IMPORTED, UNCHANGED, CHANGED, RETRANSCRIBED, SKIPPED, FAILED)
    counts = {name: sum(1 for r in results if r["outcome"] == name) for name in names}
    counts["waiting"] = sum(r["outcome"] == WAITING or r.get("source_status") not in (None, "failed") for r in results)
    counts["transcription_failed"] = sum(r.get("source_status") == "failed" for r in results)
    return {"folder": str(folder), **({"owner": owner} if owner else {}), **counts, "results": results}
