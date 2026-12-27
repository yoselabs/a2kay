"""Cutting one recording's transcript into the transcripts of several calls (a2kay-ba8o.65).

Pure rules, no store. A recorder transcript is ``[MM:SS] speaker: text`` turns (``[H:MM:SS]`` past the first hour), the
time counted from the start of the recording, after an optional ``---`` front matter block. A cut point is such a time.
A line belongs to the part that holds its time; a line with no time (a continuation) stays with the line before it, and
the front matter and anything before the first timed line stay with the first part. A later part's lines are
re-timed to its own start, so each part reads as a recording of its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, cast

from a2kay.core.entity import format_timestamp, parse_timestamp
from a2kay.core.link import Link
from a2kay.core.typed_errors import InvalidArgumentError

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

#: The asker of the question a split answers (``write-call-minutes`` files it, the split closes it).
SPLIT_ASKER = "write-call-minutes:split"
#: The owner's durable answers kept on the conversation: the recording is one call, or it was split.
ONE_CALL = "one_call"
SPLIT = "split"

_TURN = re.compile(r"^\[(?:(\d+):)?(\d{1,2}):(\d{2})\]")
_SPEAKER = re.compile(r"^\[[\d:]+\]\s*([^:\n]{1,40}):")
_OFFSET = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})")


def parse_offset(text: object, *, argument: str = "at") -> int:
    """``HH:MM:SS``, ``H:MM:SS`` or ``MM:SS`` as seconds from the start of the recording."""
    match = _OFFSET.fullmatch(text.strip()) if isinstance(text, str) else None
    if match is None:
        msg = f"invalid_argument: {argument} {text!r} is not a time in the recording (HH:MM:SS or MM:SS)"
        raise InvalidArgumentError(msg, details={"argument": argument, "value": text})
    return _seconds(match)


def format_offset(seconds: int) -> str:
    """Seconds as a transcript spells them: ``MM:SS``, ``H:MM:SS`` from the first hour."""
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _seconds(match: re.Match[str]) -> int:
    hours, minutes, seconds = (int(g or 0) for g in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _time_of(line: str) -> int | None:
    match = _TURN.match(line)
    return None if match is None else _seconds(match)


def _header(lines: list[str]) -> int:
    """How many lines the ``---`` front matter takes (0 when there is none)."""
    if not lines or lines[0].strip() != "---":
        return 0
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return i + 1
    return 0


def last_time(text: str) -> int | None:
    """The time of the last timed line, ``None`` when no line has one."""
    times = [t for line in text.splitlines() if (t := _time_of(line)) is not None]
    return max(times) if times else None


def cut(text: str, offsets: list[int]) -> list[str]:
    """``text`` as ``len(offsets) + 1`` transcripts, cut at ``offsets`` (seconds, strictly increasing, above zero).

    A part with no timed line is refused, so a cut beyond the last turn, or between two turns of one second, fails."""
    if any(b <= a for a, b in zip([0, *offsets], offsets, strict=False)):
        msg = f"invalid_argument: the cut points must be above zero and strictly increasing, got {[format_offset(o) for o in offsets]}"
        raise InvalidArgumentError(msg, details={"argument": "parts"})
    lines = text.splitlines()
    head = _header(lines)
    pieces: list[list[str]] = [lines[:head]] + [[] for _ in offsets]
    held = [0] * (len(offsets) + 1)
    current = 0
    for raw in lines[head:]:
        line = raw
        turn = _TURN.match(line)
        if turn is not None:
            at = _seconds(turn)
            current = sum(at >= o for o in offsets)
            held[current] += 1
            if current:
                line = f"[{format_offset(at - offsets[current - 1])}]{line[turn.end() :]}"
        pieces[current].append(line)
    for index, count in enumerate(held):
        if not count:
            where = "the first part" if index == 0 else f"the part starting at {format_offset(offsets[index - 1])}"
            msg = f"invalid_argument: {where} holds no transcript line; a cut point is out of range or leaves a part empty"
            raise InvalidArgumentError(msg, details={"argument": "parts"})
    return ["\n".join(piece).rstrip() + "\n" for piece in pieces]


def speakers_in(text: str) -> set[str]:
    """The labels that speak in ``text`` (``me`` of ``[00:04] me: …``)."""
    return {m.group(1).strip() for line in text.splitlines() if (m := _SPEAKER.match(line))}


# --- the plan of a split ----------------------------------------------------------------------------------------------

_INHERITED = ("medium", "channel", "tz", "time_approximate", "trust")
_LINKS = ("projects", "people", "companies", "thread")
_ID = "%Y-%m-%d_%H-%M-%SZ"
#: The link fields call attribution writes (`attribute-calls`): a project, a company, a person mentioned.
_ATTRIBUTED = ("projects", "companies", "mentions")
_WIKILINK = re.compile(r"\[\[([^\]|]+)")


@dataclass(frozen=True)
class Later:
    """A part after the first: a new conversation, written whole."""

    id: str
    title: str
    started_at: str
    fields: dict[str, object]
    #: Its transcript attachments by name: the cut of each of the original's.
    texts: dict[str, str]


@dataclass(frozen=True)
class Plan:
    """What one split writes: the new conversations, and what the original keeps."""

    title: str | None
    first_fields: dict[str, object]
    #: The original's transcript attachments by name, now cut to the first part.
    first_texts: dict[str, str]
    later: list[Later]


def _clean(part: Mapping[str, object]) -> dict[str, object]:
    return {k: v for k, v in part.items() if v is not None and v != ""}


def _specs(parts: Sequence[Mapping[str, object]]) -> tuple[list[dict[str, object]], list[int]]:
    """The parts without their empty members, and the cut points of the ones after the first."""
    specs = [_clean(p) for p in parts]
    if len(specs) < 2:
        msg = "invalid_argument: a split names at least two parts: the first, and one that starts at a cut point"
        raise InvalidArgumentError(msg, details={"argument": "parts"})
    if specs[0].get("at") is not None and parse_offset(specs[0]["at"]) != 0:
        msg = "invalid_argument: the first part starts with the recording; leave its at out (or 00:00)"
        raise InvalidArgumentError(msg, details={"argument": "parts"})
    if any("at" not in s or "title" not in s for s in specs[1:]):
        msg = "invalid_argument: each part after the first needs an at (where it starts) and a title"
        raise InvalidArgumentError(msg, details={"argument": "parts"})
    offsets = [parse_offset(s["at"]) for s in specs[1:]]
    if any(b <= a for a, b in zip([0, *offsets], offsets, strict=False)):
        msg = f"invalid_argument: the cut points must be above zero and strictly increasing, got {[format_offset(o) for o in offsets]}"
        raise InvalidArgumentError(msg, details={"argument": "parts"})
    return specs, offsets


def _first_records(records: list[dict[str, object]], hashes: Mapping[str, str], cut_at: int) -> list[dict[str, object]]:
    """The original's records after the cut: the audio's range, and the hash each cut transcript was filed with."""
    out: list[dict[str, object]] = []
    for record in records:
        if record.get("kind") == "audio":
            record = record | {"from_sec": 0, "to_sec": cut_at}  # noqa: PLW2901
        elif record.get("kind") == "transcript" and record.get("file") in hashes:
            record = record | {"sha256": hashes[record["file"]]}  # noqa: PLW2901
        out.append(record)
    filed = {r.get("file") for r in records if r.get("kind") == "transcript"}
    return out + [{"file": n, "kind": "transcript", "sha256": h} for n, h in hashes.items() if n not in filed]


def _later_records(records: list[dict[str, object]], renamed: Mapping[str, str], span: tuple[int, int | None]) -> list[dict[str, object]]:
    """A later part's records: the first part's audio at this part's range (``stored: false``: the file stays whole
    there), and its own transcripts."""
    begin, end = span
    out: list[dict[str, object]] = [
        {"file": r["file"], "kind": "audio", "stored": False, "from_sec": begin, **({} if end is None else {"to_sec": end})}
        for r in records
        if r.get("kind") == "audio"
    ]
    for new, name in renamed.items():
        held: dict[str, object] = next((r for r in records if r.get("kind") == "transcript" and r.get("file") == name), {})
        out.append({"file": new, "kind": "transcript"} | {k: held[k] for k in ("produced_by", "produced_at") if k in held})
    return out


def _target(value: object) -> str:
    """The ref of a link as a stored field or an attribution row gives it: a parsed link, a ref, a ``{ref, title}``
    or a ``[[ref|title]]``."""
    if isinstance(value, Link):
        return value.anchor
    raw = value.get("ref") if isinstance(value, dict) else value
    text = raw if isinstance(raw, str) else ""
    match = _WIKILINK.match(text)
    return (match.group(1) if match else text).strip()


def _rows(value: object) -> list[dict[str, object]]:
    """The mapping members of a stored list field; an absent or non-list field holds none."""
    return [dict(r) for r in cast("list[object]", value) if isinstance(r, dict)] if isinstance(value, list) else []


def _unattributed(fields: Mapping[str, object]) -> dict[str, object]:
    """What the first part drops of the merged recording's attribution: the machine's guesses (``auto`` links and
    ``proposed`` rows), which described both calls. The owner's own decisions (``confirmed``, ``rejected``) stay."""
    rows = _rows(fields.get("attributions"))
    machine = {_target(r.get("target")) for r in rows if r.get("status") == "auto"}
    kept = [r for r in rows if r.get("status") in {"confirmed", "rejected"}]
    out: dict[str, object] = {"attributions": kept or None}
    for name in _ATTRIBUTED:
        held = fields.get(name)
        held = cast("list[object]", held) if isinstance(held, list) else []
        left = [link for link in held if _target(link) not in machine]
        if len(left) != len(held):
            out[name] = left or None
    return out


def plan(
    *,
    entity_id: str,
    fields: Mapping[str, object],
    texts: Mapping[str, str],
    hashes: Mapping[str, str],
    parts: Sequence[Mapping[str, object]],
) -> Plan:
    """The split of the conversation ``entity_id`` (its ``fields``, its transcript ``texts`` by attachment name and the
    sha256 of each as filed) into ``parts``: the first keeps the original, each next one starts at its ``at``."""
    specs, offsets = _specs(parts)
    started = parse_timestamp(fields.get("started_at"))
    if started is None:
        msg = "invalid_argument: the conversation has no start time to place the later parts from"
        raise InvalidArgumentError(msg, details={"argument": "ref"})
    duration = fields.get("duration_sec")
    total = duration if isinstance(duration, int) else None
    if total is not None and offsets[-1] >= total:
        msg = f"invalid_argument: a cut at {format_offset(offsets[-1])} is not inside the recording ({format_offset(total)} long)"
        raise InvalidArgumentError(msg, details={"argument": "parts"})
    if not texts:
        msg = "invalid_argument: the conversation holds no transcript to cut"
        raise InvalidArgumentError(msg, details={"argument": "ref"})
    cuts = {name: cut(text, offsets) for name, text in texts.items()}
    starts, ends = [0, *offsets], [*offsets, total]
    records = _rows(fields.get("records"))
    speakers = _rows(fields.get("speakers"))

    def shared(index: int) -> dict[str, object]:
        """What every part carries: its speakers, its length, pending minutes and attribution, the record that it was split."""
        used = set().union(*(speakers_in(pieces[index]) for pieces in cuts.values()))
        out: dict[str, object] = {"speakers": [s for s in speakers if s.get("label") in used] or speakers}
        out |= {
            "minutes": "pending",
            "attribution": "pending",
            "split_decision": SPLIT,
            **{k: specs[index][k] for k in _LINKS if k in specs[index]},
        }
        end = ends[index]
        if end is not None:
            out["duration_sec"] = end - starts[index]
            if fields.get("ended_at"):
                out["ended_at"] = format_timestamp(started + timedelta(seconds=end))
        return out

    first = shared(0) | _unattributed(fields) | {"records": _first_records(records, hashes, offsets[0])}
    later: list[Later] = []
    for number, spec in enumerate(specs[1:], start=1):
        begun = started + timedelta(seconds=starts[number])
        new_id, stamp = begun.strftime(_ID), format_timestamp(begun)
        renamed = {(n.replace(entity_id, new_id, 1) if n.startswith(entity_id) else f"{new_id}.{n}"): n for n in texts}
        body = {k: fields[k] for k in _INHERITED if fields.get(k) is not None}
        body |= shared(number) | {"started_at": stamp, "records": _later_records(records, renamed, (starts[number], ends[number]))}
        later.append(Later(new_id, str(spec["title"]), stamp, body, {new: cuts[old][number] for new, old in renamed.items()}))
    first_title = specs[0].get("title")
    return Plan(first_title if isinstance(first_title, str) else None, first, {n: p[0] for n, p in cuts.items()}, later)


def starts_of(fields: Mapping[str, object], parts: Sequence[Mapping[str, object]]) -> list[tuple[str, str]]:
    """``(id, started_at)`` of each part after the first, as a split at these cuts would make them."""
    _, offsets = _specs(parts)
    started = parse_timestamp(fields.get("started_at"))
    if started is None:
        msg = "invalid_argument: the conversation has no start time to place the later parts from"
        raise InvalidArgumentError(msg, details={"argument": "ref"})
    return [((begun := started + timedelta(seconds=o)).strftime(_ID), format_timestamp(begun)) for o in offsets]
