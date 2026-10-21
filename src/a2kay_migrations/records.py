"""Projection per attachment; a call's body is its minutes (ADR 0054, vault format 3): a step of ``a2kay migrate``.

The step converts a vault in one idempotent pass and says in a sentence what it changed:

- **Kind files.** A kind no longer declares a projection: ``projection:`` leaves every kind file in
  ``.a2kay/ontology/``, edited or not. A kernel vault gets the inline kinds ``record`` and ``speaker``
  a call's ``records`` and ``speakers`` are made of.
- **Projections.** The entity-level ``projection_status`` and ``projection`` keys and the managed region
  (``<!-- a2kay:projection start -->`` ... ``end -->``) leave every note. A region that holds text becomes
  the projection file of the attachment it was converted from (the first with role ``source``), written
  beside it as ``{name}.md`` and recorded ``done`` with the engine and fidelity the entity carried; the
  text outside the region stays the body. Every attachment entry with no projection gets the one a new
  attachment records: ``pending`` for a format a converter reads, which the ``project-attachment`` job's
  sweep then writes (the migration converts nothing itself); ``none`` for a binary nothing reads.
- **Calls** (``type: conversation`` by the time this runs: ``conversations.py`` renames them first). A
  transcript in the body (its ``[mm:ss] speaker:`` lines, and any ``## ... transcript`` sections, after the
  minutes) moves to ``{id}.transcript.md``,
  an attachment with role ``transcript``; when a text attachment already
  holds that transcript it takes the role instead, and no second copy is written. A text attachment of
  timestamped lines is the transcript too. The sentence pointing at an attachment ("Verbatim transcript
  is the attachment ...") goes. ``audio``, ``transcriber`` and ``transcribed_at`` become ``records``
  (a recording is ``stored: false``); ``extra.speakers`` becomes ``speakers``. A call left with no minutes
  is ``minutes: pending``. A transcript that another heading interrupts is left, and named.
- **The job.** A vault's copy of ``project_attachment.py`` that still writes the managed region imports code
  that is gone, so it is replaced by the shipped job even without ``--refresh-jobs``; job trust is granted again.
"""

from __future__ import annotations

import hashlib
import io
import re
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from a2kay.bootstrap.install import record_shipped
from a2kay.core.attachments import attachments_dir, projection_name
from a2kay.core.vault_paths import is_attachment
from a2kay.services.projection import initial

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.layout import VaultLayout

#: The inline kinds the kernel ships for a call's files and speakers.
INLINE_KINDS: tuple[str, ...] = ("record", "speaker")

_YAML = round_trip_yaml()
_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_REGION = re.compile(
    r"[ \t]*<!-- a2kay:projection start -->[ \t]*\n?(?P<text>.*?)\n?[ \t]*<!-- a2kay:projection end -->[ \t]*\n?", re.DOTALL
)
#: One line of a recorder's transcript: ``[mm:ss] speaker: text`` (an hour in front when it ran that long).
_STAMP = re.compile(r"^\[(?:\d{1,2}:)?\d{1,2}:\d{2}\][ \t]*[^:\n]{1,60}:")
_HEADING = re.compile(r"^#{1,6}[ \t]")
_TRANSCRIPT_HEADING = re.compile(r"^#{1,6}[ \t].*\btranscript\b", re.IGNORECASE)
_RULE = re.compile(r"^[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*$")
_POINTER = re.compile(r"^Verbatim transcript is the attachment\b")
_TEXT_MEDIA = frozenset({"text/markdown", "text/plain"})
_OLD_CALL_FIELDS = ("audio", "transcriber", "transcribed_at")


@dataclass
class _Tally:
    kind_files: list[str] = field(default_factory=list)
    inline_kinds: list[str] = field(default_factory=list)
    regions: int = 0
    unstamped: int = 0
    scheduled: int = 0
    no_converter: int = 0
    split: int = 0
    adopted: int = 0
    pointers: int = 0
    recorded: int = 0
    speakers: int = 0
    pending_minutes: int = 0
    to_review: list[str] = field(default_factory=list)


def migrate_records(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Convert the vault at ``layout`` to projections per attachment and calls whose body is the minutes."""
    tally = _Tally()
    _kind_files(layout, tally)
    _job(layout, say)
    root = layout.vault_root
    for path in _notes(root):
        _note(root, path, tally)
    if tally.kind_files:
        say(f"a kind declares no projection now (ADR 0054): removed it from {', '.join(tally.kind_files)}")
    if tally.inline_kinds:
        say(f"added the inline kinds {', '.join(tally.inline_kinds)}, which a call's records and speakers are made of")
    if tally.regions or tally.unstamped:
        say(
            f"projections live beside their attachment now (ADR 0054): {tally.regions} body region(s) became projection files, "
            f"{tally.unstamped} note(s) lost projection_status"
        )
    if tally.scheduled or tally.no_converter:
        say(
            f"{tally.scheduled} attachment(s) wait for their projection, written by the project-attachment job on its next sweep "
            f"(grant job trust if it is not granted: `a2kay admin trust_vault`); {tally.no_converter} have no converter"
        )
    if tally.split or tally.adopted or tally.pointers:
        say(
            f"a call's body is its minutes (ADR 0054): {tally.split} transcript(s) moved out of the body into {{id}}.transcript.md, "
            f"{tally.adopted} attachment(s) became the call's transcript, {tally.pointers} pointer sentence(s) removed"
        )
    if tally.recorded or tally.speakers or tally.pending_minutes:
        say(
            f"{tally.recorded} call(s) list their files in records, {tally.speakers} name their speakers, "
            f"{tally.pending_minutes} have minutes: pending (no minutes written yet)"
        )
    if tally.to_review:
        say(f"left {len(tally.to_review)} call(s) whose transcript a heading interrupts; split them by hand: {', '.join(tally.to_review)}")


# --- the kind files ------------------------------------------------------------------------


def _kind_files(layout: VaultLayout, tally: _Tally) -> None:
    ontology = layout.ontology_dir
    if not ontology.is_dir():
        return
    for path in sorted(ontology.glob("*.yml")):
        doc = _load(path, mentions="projection")
        if doc is not None and "projection" in doc:
            del doc["projection"]
            _dump(path, doc)
            tally.kind_files.append(path.name)
    if not (ontology / "conversation.yml").is_file() or "kernel" not in _installed(layout):
        return
    shipped = Path(str(files("a2kay.bootstrap"))) / "plugins" / "kernel" / "ontology"
    for kind in INLINE_KINDS:
        target = ontology / f"{kind}.yml"
        if not target.exists():
            shutil.copyfile(shipped / f"{kind}.yml", target)
            tally.inline_kinds.append(kind)
    # The ledger notes the copies as shipped, so a later shipped change refreshes them.
    record_shipped(layout, {f"{kind}.yml": shipped / f"{kind}.yml" for kind in tally.inline_kinds})


def _job(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Replace a copy of the projection job that writes the retired managed region: it can only fail now."""
    copy = layout.jobs_dir / "project_attachment.py"
    if not copy.is_file() or "replace_region" not in copy.read_text(encoding="utf-8"):
        return
    shutil.copyfile(Path(str(files("a2kay.bootstrap"))) / "jobs" / "project_attachment.py", copy)
    say(
        "replaced .a2kay/jobs/project_attachment.py, which wrote the retired managed region, with the shipped job "
        "(git keeps your copy). A changed job invalidates job trust, so grant it again: `a2kay admin trust_vault`"
    )


def _installed(layout: VaultLayout) -> list[str]:
    doc = _load(layout.plugin_marker) if layout.plugin_marker.is_file() else None
    installed = doc.get("installed") if doc else None
    return [str(name) for name in cast("list[Any]", installed)] if isinstance(installed, list) else []


# --- the notes -----------------------------------------------------------------------------


def _note(root: Path, path: Path, tally: _Tally) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    split = _split(text)
    if split is None:
        return
    front, body = split
    folder = attachments_dir(path)
    changed = _projection(front, body, folder, tally)
    if changed is not None:
        body = changed
    entries = _entries(front)
    if front.get("type") == "conversation":
        body = _call(root, path, (front, body), entries, tally)
    scheduled = _schedule(entries, tally)
    new = _join(front, body)
    if scheduled or new != text:
        atomic_write_text(path, new)


def _projection(front: CommentedMap, body: str, folder: Path, tally: _Tally) -> str | None:
    """Move an entity-level projection onto its attachment: the region's text into the projection file."""
    status = front.pop("projection_status", None)
    detail = front.pop("projection", None) if status is not None else None
    found = _REGION.search(body)
    if status is None and found is None:
        return None
    tally.unstamped += status is not None
    if found is None:
        return body
    text = found["text"].strip("\n")
    source = next((e for e in _entries(front) if e.get("role") == "source"), None)
    if text and status == "done" and source is not None and source.get("name"):
        name = str(source["name"])
        folder.mkdir(parents=True, exist_ok=True)
        atomic_write_text(folder / projection_name(name), text + "\n")
        info = cast("dict[str, Any]", detail) if isinstance(detail, dict) else {}
        source["projection"] = _flow(
            {"status": "done", "file": projection_name(name), "engine": info.get("engine"), "fidelity": info.get("fidelity")}
        )
        tally.regions += 1
    rest = (body[: found.start()] + body[found.end() :]).strip("\n")
    return rest + "\n" if rest else ""


def _schedule(entries: list[CommentedMap], tally: _Tally) -> bool:
    """Give each entry with no projection the one a new attachment records; whether any changed."""
    changed = False
    for entry in entries:
        if "projection" in entry or not entry.get("name"):
            continue
        found = initial(str(entry["name"]), str(entry.get("media_type") or ""))
        if found is None:
            continue
        entry["projection"] = _flow(found.model_dump(exclude_none=True))
        tally.scheduled += found.status == "pending"
        tally.no_converter += found.status == "none"
        changed = True
    return changed


# --- the calls -----------------------------------------------------------------------------


def _call(root: Path, path: Path, note: tuple[CommentedMap, str], entries: list[CommentedMap], tally: _Tally) -> str:
    """A call's body becomes its minutes, its transcript an attachment, its files ``records``."""
    front, body = note
    folder = attachments_dir(path)
    minutes, transcript = _cut(body)
    if transcript is None and _has_stamps(body):
        tally.to_review.append(path.relative_to(root).as_posix())
    if transcript is not None:
        held = next((e for e in entries if _holds(folder, e, transcript)), None)
        if held is None:
            name = f"{path.stem}.transcript.md"
            data = transcript.encode("utf-8")
            folder.mkdir(parents=True, exist_ok=True)
            atomic_write_text(folder / name, transcript)
            entry = CommentedMap(
                [("name", name), ("media_type", "text/markdown"), ("size", len(data)), ("sha256", hashlib.sha256(data).hexdigest())]
            )
            entry["role"] = "transcript"
            _attachments(front).append(entry)
            entries.append(entry)
            tally.split += 1
        elif held.get("role") != "transcript":
            held["role"] = "transcript"
            tally.adopted += 1
        body = minutes
    for entry in entries:
        if entry.get("role") != "transcript" and str(entry.get("media_type")) in _TEXT_MEDIA and _stamped_file(folder, entry):
            entry["role"] = "transcript"
            tally.adopted += 1
    body, pointers = _drop_pointer(body)
    tally.pointers += pointers
    _records(front, path.stem, entries, tally)
    _speakers(front, tally)
    if not body.strip() and front.get("minutes") != "pending":
        front["minutes"] = "pending"
        tally.pending_minutes += 1
    return body


def _cut(body: str) -> tuple[str, str | None]:
    """``(minutes, transcript)``: the body split at its transcript, or ``(body, None)`` when it holds none to move.

    The transcript starts at the first stamped line or ``## ... transcript`` heading and runs to the end; a
    heading inside it that is not a transcript's is the author's structure, so the body is left as it is."""
    lines = body.split("\n")
    stamps = [i for i, line in enumerate(lines) if _STAMP.match(line)]
    if not stamps:
        return body, None
    named = [i for i, line in enumerate(lines) if _TRANSCRIPT_HEADING.match(line)]
    first = min([stamps[0], *named[:1]])
    if any(_HEADING.match(line) and not _TRANSCRIPT_HEADING.match(line) for line in lines[first:]):
        return body, None
    cut = first
    while cut > 0 and (not lines[cut - 1].strip() or _RULE.match(lines[cut - 1])):
        cut -= 1
    minutes = "\n".join(lines[:cut]).rstrip()
    transcript = "\n".join(lines[first:]).strip() + "\n"
    return (minutes + "\n" if minutes else ""), transcript


def _has_stamps(body: str) -> bool:
    return any(_STAMP.match(line) for line in body.split("\n"))


def _holds(folder: Path, entry: CommentedMap, transcript: str) -> bool:
    """Whether the text attachment ``entry`` already holds ``transcript`` (whitespace aside)."""
    if str(entry.get("media_type")) not in _TEXT_MEDIA:
        return False
    try:
        held = (folder / str(entry.get("name"))).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return _squeeze(transcript) in _squeeze(held)


def _squeeze(text: str) -> str:
    return " ".join(text.split())


def _stamped_file(folder: Path, entry: CommentedMap) -> bool:
    try:
        text = (folder / str(entry.get("name"))).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return _has_stamps(text)


def _drop_pointer(body: str) -> tuple[str, int]:
    paragraphs = body.split("\n\n")
    kept = [p for p in paragraphs if not _POINTER.match(p.strip())]
    if len(kept) == len(paragraphs):
        return body, 0
    rest = "\n\n".join(kept).strip("\n")
    return (rest + "\n" if rest else ""), len(paragraphs) - len(kept)


def _records(front: CommentedMap, call_id: str, entries: list[CommentedMap], tally: _Tally) -> None:
    """``audio``, ``transcriber`` and ``transcribed_at``, and the transcript attachment, as ``records``."""
    audio = front.get("audio")
    producer, produced_at = front.get("transcriber"), front.get("transcribed_at")
    transcripts = [str(e["name"]) for e in entries if e.get("role") == "transcript" and e.get("name")]
    if audio is None and producer is None and produced_at is None and not transcripts:
        return
    records = front.get("records")
    listed = cast("CommentedSeq", records) if isinstance(records, list) else CommentedSeq()
    held = {str(r.get("file")) for r in listed if isinstance(r, dict)}
    files_: list[str] = [str(a) for a in cast("list[Any]", audio)] if isinstance(audio, list) else ([str(audio)] if audio else [])
    added = [_flow({"file": f, "kind": "audio", "stored": False}) for f in files_ if f not in held]
    made = {"produced_by": producer, "produced_at": _text(produced_at)}
    if not transcripts and (producer is not None or produced_at is not None):
        added.append(_flow({"file": f"{call_id}.transcript.md", "kind": "transcript", "stored": False, **made}))
    added += [_flow({"file": t, "kind": "transcript", **made}) for t in transcripts if t not in held]
    if not added and not any(key in front for key in _OLD_CALL_FIELDS):
        return
    at = min((list(front).index(k) for k in _OLD_CALL_FIELDS if k in front), default=None)
    for key in _OLD_CALL_FIELDS:
        front.pop(key, None)
    listed.extend(added)
    if "records" not in front:
        front.insert(at if at is not None else len(front), "records", listed)
    tally.recorded += 1


def _speakers(front: CommentedMap, tally: _Tally) -> None:
    """``extra.speakers`` (a label -> channel map) as ``speakers``."""
    extra = front.get("extra")
    if not isinstance(extra, dict) or not isinstance(extra.get("speakers"), dict) or "speakers" in front:
        return
    labels = cast("dict[str, Any]", extra.pop("speakers"))
    front.insert(
        list(front).index("extra"), "speakers", CommentedSeq([_flow({"label": k, "basis": f"{v} channel"}) for k, v in labels.items()])
    )
    if not extra:
        del front["extra"]
    tally.speakers += 1


# --- the files -----------------------------------------------------------------------------


def _notes(root: Path) -> list[Path]:
    rels = {p: p.relative_to(root) for p in root.rglob("*.md")}
    return sorted(p for p, rel in rels.items() if not any(part.startswith(".") for part in rel.parts) and not is_attachment(rel))


def _split(text: str) -> tuple[CommentedMap, str] | None:
    match = _FRONT.match(text)
    if match is None:
        return None
    try:
        front = _YAML.load(match["front"])
    except Exception:  # noqa: BLE001 — a note this cannot read is not one this step converts
        return None
    return (front, text[match.end() :]) if isinstance(front, CommentedMap) else None


def _join(front: CommentedMap, body: str) -> str:
    buf = io.StringIO()
    _YAML.dump(front, buf)
    return f"---\n{buf.getvalue()}---\n{body}"


def _attachments(front: CommentedMap) -> CommentedSeq:
    held = front.get("attachments")
    if not isinstance(held, list):
        held = CommentedSeq()
        front["attachments"] = held
    return cast("CommentedSeq", held)


def _entries(front: CommentedMap) -> list[CommentedMap]:
    held = front.get("attachments")
    return [e for e in cast("list[Any]", held) if isinstance(e, CommentedMap)] if isinstance(held, list) else []


def _flow(values: dict[str, Any]) -> CommentedMap:
    mapping = CommentedMap((k, v) for k, v in values.items() if v is not None)
    mapping.fa.set_flow_style()
    return mapping


def _text(value: object) -> str | None:
    """A stored timestamp as the text a ``datetime`` field holds."""
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z") if isinstance(value, (datetime, date)) else str(value)


def _load(path: Path, *, mentions: str | None = None) -> CommentedMap | None:
    """``path`` as a round-trip map, or ``None``: unreadable, not a map, or its text never says ``mentions``."""
    try:
        text = path.read_text(encoding="utf-8")
        if mentions is not None and mentions not in text:
            return None
        raw = _YAML.load(text)
    except Exception:  # noqa: BLE001 — a file this cannot read is the loader's finding, not a reason to stop
        return None
    return raw if isinstance(raw, CommentedMap) else None


def _dump(path: Path, doc: CommentedMap) -> None:
    buf = io.StringIO()
    _YAML.dump(doc, buf)
    atomic_write_text(path, buf.getvalue())


__all__ = ["INLINE_KINDS", "migrate_records"]
