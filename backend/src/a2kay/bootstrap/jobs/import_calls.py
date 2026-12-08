"""import-calls — files the call recorder's transcripts as conversations (a2kay-6x01.7).

The recorder publishes ``{day}/{session}.md`` under a calls folder (its "Transcript format" v2 to v5: YAML
front matter, then ``[MM:SS] speaker: text`` turns), each written atomically, so a file that is visible
is complete. This job reads that folder and files each recording as ONE ``conversation``:

- the id is the recording's start instant (``recorded_at``), as every conversation's id is;
- the transcript is attached whole (role ``transcript``), the audio is only *referenced*
  (``records`` with ``stored: false``), the manifest and the WAVs stay where they are;
- ``trust: low``, ``minutes: pending`` and ``attribution: pending``: the text is data, and nobody has written minutes
  or attributed the call yet;
- ``projects``, ``people`` and ``participants`` are left empty: the recorder's labels (``others``, ``S1``, ``P17``)
  are tracks, not names, and matching is a later, separate step (the ``attribute-calls`` job). The one exception is the
  v4 ``people:`` map (track to name): a track it names gets ``person`` only when exactly one person of the vault has that
  title, and stays an unmatched track (a warning) otherwise; The one label that is a person is ``me``, the
  microphone: it is the owner, named from ``Profile/me`` (its title or legal name) when exactly one person
  of the vault has that title, and left without a person otherwise;
- the recording's calendar entries (it may overlap several meetings) map to ``event_title``: the
  entry that overlaps the recording most. The conversation kind has no field for a list of
  meetings, so when there are several the body lists them all, as scheduled, not observed.

It never writes into the recorder's folder. A recording already on file is a no-op; one on file
whose transcript bytes differ (the recorder re-queues a session when its file is deleted, so a new
transcription of one session_id is normal) is reported as ``changed`` and left as it was. With the job argument
``retranscribed: "attach"`` the new transcript is instead attached *beside* the old one (``<id>.v<n>.md``, role
``transcript``): one more ``records`` entry and the diarized tracks the conversation lacks, nothing else (not the
minutes, title, participants, projects or trust), and the old attachment keeps its name. ``limit`` caps how many
are attached in one run, so a vault takes them in batches. Further revisions of the same format
use their content hash in the name, retaining every earlier attachment.

The five-minute schedule rescans the folder, including missed recordings. Stored attachment hashes are its durable
progress; no cursor can strand a file. A run first pages the conversations with their attachment hashes out of the index
(:func:`indexed_hashes`, one ``find`` per 500), and a recording whose hash is among its conversation's is ``unchanged``
with no read. Any other is read and decided as before: the index never says "not on file", so one not yet indexed, a
withheld one, or a split copy whose hash is only in ``records`` keeps its read, and a rescan costs a read per new or
changed recording, not per recording (a2kay-z7pn; it was about 90 s for 670 on 2026-11-12). ``max_imports`` bounds new
conversations per run (zero defers new calls); it does not prevent checking existing recordings. Results
separate ``waiting`` and ``transcription_failed`` from vault failures. No model is invoked.

The folder is the job argument ``folder``, else ``A2KAY_CALLS_DIR`` (also an allowed attach folder).
Nothing is hard-coded. The per-file work is :func:`import_call`, so a watcher can call it for one file.
"""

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
    "kinds": ["conversation"],
    "schedule": "5m",
    "timeout_seconds": 600,
}

CALLS_ENV = "A2KAY_CALLS_DIR"
_KIND = "conversation"
#: The recorder's transcript formats this job reads. v3 adds diarized tracks (``S1``, ``S2``) of the system audio;
#: v4 adds ``P<n>`` tracks and a ``people:`` map of track to name; v5 adds ``people_source`` (track to ``calendar`` or
#: ``hint``) and ``attendees``, which this job does not store (the conversation has no field for the invite's addresses).
_FORMAT_VERSIONS = (2, 3, 4, 5)
_UNSUPPORTED = "unsupported_transcript_version"
_DEFAULT_SPEAKERS = (("me", "microphone"), ("others", "system audio"))
#: Rows per page of the index read.
_PAGE = 500

#: Outcomes of one file, as the result names them.
IMPORTED, UNCHANGED, CHANGED, RETRANSCRIBED, SKIPPED, FAILED = "imported", "unchanged", "changed", "retranscribed", "skipped", "failed"
WAITING = "waiting"


class UnreadableRecording(ValueError):  # noqa: N818 — a reason, not an error class anyone catches by name
    """A file in the calls folder that is not a recording this job can read; the message says why."""


class UnsupportedVersion(UnreadableRecording):
    """A recorder transcript of a format this job does not read; ``version`` is what the file claims."""

    def __init__(self, version: object) -> None:
        self.version = version
        names = ", ".join(map(str, _FORMAT_VERSIONS[:-1])) + f" and {_FORMAT_VERSIONS[-1]}"
        super().__init__(f"transcript_version is {version!r}; only {names} are read")


class Recording(NamedTuple):
    """What a recorder transcript says that the conversation needs; unknown front matter keys are ignored.

    A NamedTuple, not a dataclass: a job file is loaded by path, outside ``sys.modules``, where a dataclass
    under ``from __future__ import annotations`` cannot resolve its own module."""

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
    #: The recorder's transcript format version, named in the attachment of a re-transcription.
    version: int = 2
    #: The recorder's tracks as ``(label, basis)``: ``me`` and ``others``, and in v3 each diarized ``S<n>``. Never a person.
    speakers: tuple[tuple[str, str], ...] = _DEFAULT_SPEAKERS
    #: The v4 ``people:`` map as ``(track, name)`` for the tracks it names; empty for older formats.
    named: tuple[tuple[str, str], ...] = ()

    @property
    def id(self) -> str:
        return self.started_at.strftime("%Y-%m-%d_%H-%M-%SZ")


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _instant(value: object) -> datetime:
    """``recorded_at`` as a UTC instant; a bare YAML timestamp is read the same as a quoted one."""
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
    """The YAML block between the first two ``---`` lines of ``text``."""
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
    """A recorder transcript (Transcript format v2) as a :class:`Recording`.

    Raises :class:`UnreadableRecording` for what is not one: no front matter, another ``kind`` or
    format version, no readable ``recorded_at``.
    """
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
    """The ``people:`` map as ``(track, name)``. A list (v2 and v3 wrote one) or an empty name names no track.

    From v5 a name counts only when ``people_source`` says ``calendar`` for its track: a ``hint`` (or no source) is a guess
    from the audio that may be junk (a pronoun contraction), so it is never matched and the track stays unmatched."""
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
    """The recorder's ``speakers`` map as tracks. ``me`` is the microphone and ``others`` the system audio, as before; any
    other label (``S1``, ``S2``) is a diarized part of the system audio, i.e. of the others, and names no one."""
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
    """A calendar title as plain text: link markup (``|``, ``[[``, ``]]``) becomes a space, as a title's rule asks."""
    return " ".join(_LINK_MARKUP.sub(" ", title).split())


def covering_event(recording: Recording) -> str | None:
    """The calendar entry that overlaps the recording most (the first, on a tie), for ``event_title``."""
    span_end = float(recording.duration_sec or 0)
    best: tuple[float, str] | None = None
    for title, begin, end in recording.calendar:
        overlap = max(0.0, min(end, span_end) - max(begin, 0.0))
        if best is None or overlap > best[0]:
            best = (overlap, title)
    return None if best is None else best[1]


def event_during(calendar: tuple[tuple[str, float, float], ...], begin: float, end: float) -> str | None:
    """The calendar entry, as a plain title, that overlaps ``begin`` to ``end`` seconds most; ``None`` when none overlaps
    or two overlap equally (a tie names nothing)."""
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
    """The meeting's title and the moment: a weekly meeting repeats its title, and a title is one conversation's."""
    stamp = recording.started_at.strftime("%Y-%m-%d %H:%M:%SZ")
    event = covering_event(recording)
    return f"{_plain(event) if event else 'Call'}, {stamp}"


def _body(recording: Recording) -> str:
    """Empty for one plain-titled meeting or none; else the calendar the recording overlapped, since the kind has one event
    field, and the recorder's own words for a title that had to be made plain (in code, so its markup is no link)."""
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
    """The conversation at ``ref``; ``None`` when none is on file."""
    try:
        return ctx.read(ref=ref)
    except NotFoundError:
        return None


def _attach_beside(ctx: JobCtx, held: EntityRead, recording: Recording, path: Path, digest: str) -> None:
    """Attach the new transcript beside the ones on file and add only what it brings: its ``records`` entry and the
    diarized tracks the conversation lacks. Everything else the conversation holds is left as it is."""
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
    """What a refusal of one file means: ``skipped`` when nothing is owed (the owner deleted its id, or the conversation is private or
    restricted), so a rerun is quiet; else ``failed`` with the vault's words."""
    if isinstance(exc, IdExistsError) and "belonged to a deleted entity" in str(exc):  # an id is never given out twice
        return {"outcome": SKIPPED, "reason": "id was deleted by the owner"}
    if isinstance(exc, PrivateWithheldError | RestrictedError | ConsentDeclinedError):
        return {"outcome": SKIPPED, "reason": "private or restricted, needs the owner"}
    return {"outcome": FAILED, "reason": str(exc)}


def _on_file(ctx: JobCtx, held: EntityRead, recording: Recording, path: Path, digest: str, *, attach_new: bool) -> dict[str, object]:
    """The outcome for a recording whose conversation is already on file."""
    # A record's `sha256` is the file as first filed, kept when a split cut the copy held: the whole recording is still on file.
    filed = [r.get("sha256") for r in cast("list[dict[str, object]]", held.fields.get("records") or [])]
    if digest in [a.sha256 for a in held.meta.attachments if a.sha256] or digest in filed:
        return {"outcome": UNCHANGED}
    if attach_new:
        _attach_beside(ctx, held, recording, path, digest)
        return {"outcome": RETRANSCRIBED, "sha256": digest}
    return {"outcome": CHANGED, "sha256": digest, "reason": "the transcript differs from the one on file; not overwritten"}


def owner_person(ctx: JobCtx) -> str | None:
    """The ref of the person the owner is: the one person whose title is the profile's title or legal name.

    Deterministic and never a guess: no profile, no such person, or two of them give ``None``."""
    try:
        profile = ctx.read(ref="profile/me")
    except NotFoundError:
        return None
    names = {n.casefold() for n in (_text(profile.title), _text(profile.fields.get("legal_name"))) if n}
    persons = _persons(ctx)
    found = list(dict.fromkeys(ref for name in names for ref in persons.get(name, ())))
    return found[0] if len(found) == 1 else None


def _persons(ctx: JobCtx) -> dict[str, list[str]]:
    """Every person of the vault by case-folded title, in pages of 200."""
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
    """Case-folded title to ref, for the titles exactly one person has: a name the recorder's ``people:`` map gives is
    matched only by an unambiguous title, never guessed."""
    return {title: refs[0] for title, refs in _persons(ctx).items() if len(refs) == 1}


def indexed_hashes(ctx: JobCtx) -> dict[str, frozenset[str]]:
    """Each conversation's ref and the sha256 of every file attached to it, as the index holds them, in pages of 500."""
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
    """File one recorder transcript; the outcome as a result row.

    Never raises for a bad *file*: it is ``failed`` (unreadable, or refused by the vault) or ``skipped``
    (a failed transcription: empty body, nothing to file; or see :func:`_refusal`). A watcher calls this with the path it saw.
    ``attach_new`` attaches a different transcript of a recording on file beside the old one (``retranscribed``),
    instead of reporting ``changed``. ``indexed`` (:func:`indexed_hashes`) settles an ``unchanged`` one without a read.
    ``people`` (:func:`unique_people`) resolves the tracks a v4 ``people:`` map names. A file of a format this job does not
    read is ``failed`` with ``cause`` and ``transcript_version``, the shape the fail-loud ask reads (a2kay-73yp).
    """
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
    # The index may say a file is on file, never that it is not: anything else is read and decided below.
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
    """The transcripts under ``folder``: ``.md`` files one level down (the day folders), and loose ones, in name order.
    A hidden entry (the recorder's ``.inprogress`` staging) is never read."""
    found = [p for p in folder.rglob("*.md") if not any(part.startswith(".") for part in p.relative_to(folder).parts)]
    return sorted(found, key=lambda p: str(p.relative_to(folder)))


def calls_folder(args: dict[str, object]) -> Path | None:
    """The folder to read: the ``folder`` argument, else ``A2KAY_CALLS_DIR``; ``None`` when neither is set
    (a job that runs every minute on every install must not fail where nothing is configured), and a clear
    error when the one given is not a folder."""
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
