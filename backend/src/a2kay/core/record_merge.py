from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import TYPE_CHECKING

from any_markdown import Markdown

from a2kay.core.entity import parse_timestamp

if TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from datetime import datetime

_ABSENT = object()


class Writer(Enum):
    PERSON = "person"
    HAND = "hand"
    FREE_JOB = "free_job"
    PAID_JOB = "paid_job"


class SideName(Enum):
    PUBLISHED = "published"
    LATE = "late"


class Field(Enum):
    BODY = "body"


@dataclass(frozen=True)
class Record:
    fields: Mapping[str, object]
    body: str


@dataclass(frozen=True)
class Side:
    record: Record | None
    writers: frozenset[Writer]
    written_at: datetime | None
    field_times: Mapping[str | Field, datetime | None] = field(default_factory=dict)
    job_run: str | None = None
    job_names: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Ask:
    side: SideName
    record: Record | None
    field: str | Field | None = None
    value: object = None
    attachment_name: str | None = None
    value_present: bool = True


@dataclass(frozen=True)
class JobMarker:
    side: SideName
    job_run: str | None


@dataclass(frozen=True)
class Outcome:
    record: Record | None
    dropped: frozenset[SideName] = frozenset()
    asks: tuple[Ask, ...] = ()
    redo: tuple[JobMarker, ...] = ()
    reapply_paid_answer: tuple[JobMarker, ...] = ()
    needs_owner: bool = False


@dataclass(frozen=True)
class _MergedField:
    value: object
    asks: tuple[Ask, ...] = ()
    clash: bool = False


@dataclass(frozen=True)
class _FieldValues:
    name: str | Field
    base: object
    published: object
    late: object


@dataclass(frozen=True)
class _MergedRecord:
    record: Record
    asks: tuple[Ask, ...]
    clash: bool


def merge_record(
    base: Record | None,
    published: Side,
    late: Side,
    *,
    set_fields: Collection[str],
    problems: Callable[[Record], Collection[str]],
) -> Outcome:
    if base is None and published.record is not None and late.record is not None:
        return _creation(published, late, set_fields, problems)
    if base is not None and published.record != late.record and published.job_names & late.job_names:
        return _whole(published, late, prefer_published=True)
    if (decision := _resolve_presence(base, published, late)) is not None:
        return decision
    sent, unsent = published.record, late.record
    if sent is None or unsent is None:
        return _whole(published, late)
    merged = _merge_fields(base, published, late, set_fields, (sent, unsent))
    if (merged.clash and _has_job(published, late)) or (set(problems(merged.record)) - set(problems(sent)) - set(problems(unsent))):
        return _whole(published, late)
    return Outcome(merged.record, dropped=frozenset(ask.side for ask in merged.asks), asks=merged.asks)


def _creation(published: Side, late: Side, set_fields: Collection[str], problems: Callable[[Record], Collection[str]]) -> Outcome:
    sent, unsent = published.record, late.record
    if sent is None or unsent is None:
        raise TypeError
    sides = tuple(replace(side, written_at=None, field_times={}) for side in (published, late))
    fields = _merge_fields(None, sides[0], sides[1], set_fields, (replace(sent, body=""), replace(unsent, body="")))
    body, clash = _creation_body(sent.body, unsent.body)
    result = Record(fields.record.fields, body)
    human = bool((published.writers | late.writers) & {Writer.PERSON, Writer.HAND})
    asks = (Ask(SideName.LATE, unsent),) if human and (fields.clash or clash) else ()
    if set(problems(result)) - set(problems(sent)) - set(problems(unsent)):
        late_wins = _late_newer(published.written_at, late.written_at)
        winner, loser = (unsent, sent) if late_wins else (sent, unsent)
        side = published if late_wins else late
        name = SideName.PUBLISHED if late_wins else SideName.LATE
        asks = (Ask(name, loser),) if side.writers & {Writer.PERSON, Writer.HAND} else ()
        return Outcome(winner, asks=asks)
    return Outcome(result, asks=asks)


def _creation_body(sent: str, unsent: str) -> tuple[str, bool]:
    if sent in unsent:
        return unsent, False
    if unsent in sent:
        return sent, False
    left, right = _creation_sections(sent), _creation_sections(unsent)
    out = dict(left)
    clash = False
    for key, value in right.items():
        old = out.get(key, "")
        if not old or old in value:
            out[key] = value
        elif value not in old:
            clash = True
    parts = list(out.values())
    return "".join(
        value + ("\n" if index + 1 < len(parts) and value and not value.endswith("\n") else "") for index, value in enumerate(parts)
    ), clash


def _creation_sections(body: str) -> dict[tuple[int, str, int], str]:
    sections = Markdown(body).sections
    starts = [(section.start, section.level, section.heading) for section in sections]
    if not starts or starts[0][0] != 0:
        starts.insert(0, (0, 0, ""))
    found: dict[tuple[int, str, int], str] = {}
    counts: dict[tuple[int, str], int] = {}
    for index, (start, level, heading) in enumerate(starts):
        key = (level, heading.casefold())
        occurrence = counts.get(key, 0)
        counts[key] = occurrence + 1
        end = starts[index + 1][0] if index + 1 < len(starts) else len(body)
        found[*key, occurrence] = body[start:end]
    return found


def _resolve_presence(base: Record | None, published: Side, late: Side) -> Outcome | None:
    sent, unsent = published.record, late.record
    if sent == unsent:
        return Outcome(sent)
    if sent is None or unsent is None:
        if sent == base:
            return Outcome(unsent)
        if unsent == base:
            return Outcome(sent)
        return _whole(published, late)
    return None


def _merge_fields(
    base: Record | None, published: Side, late: Side, set_fields: Collection[str], records: tuple[Record, Record]
) -> _MergedRecord:
    sent, unsent = records
    merged: dict[str, object] = {}
    asks: list[Ask] = []
    clash = False
    old = base.fields if base is not None else {}
    names = sorted(old.keys() | sent.fields.keys() | unsent.fields.keys())
    for name in names:
        values = _FieldValues(name, old.get(name, _ABSENT), sent.fields.get(name, _ABSENT), unsent.fields.get(name, _ABSENT))
        value = _merge_field(values, published, late, set_fields)
        if value.value is not _ABSENT:
            merged[name] = value.value
        asks.extend(value.asks)
        clash |= value.clash
    body = _ordinary(_FieldValues(Field.BODY, base.body if base is not None else _ABSENT, sent.body, unsent.body), published, late)
    asks.extend(body.asks)
    clash |= body.clash
    if not isinstance(body.value, str):
        raise TypeError
    return _MergedRecord(Record(merged, body.value), tuple(asks), clash)


def _class(side: Side) -> Writer:
    if Writer.PAID_JOB in side.writers:
        return Writer.PAID_JOB
    if side.writers & {Writer.PERSON, Writer.HAND}:
        return Writer.PERSON
    return Writer.FREE_JOB


def _has_job(published: Side, late: Side) -> bool:
    return bool((published.writers | late.writers) & {Writer.FREE_JOB, Writer.PAID_JOB})


def _only_jobs(side: Side) -> bool:
    return bool(side.writers) and side.writers <= {Writer.FREE_JOB, Writer.PAID_JOB}


def _late_newer(published_time: datetime | None, late_time: datetime | None) -> bool:
    sent, unsent = parse_timestamp(published_time), parse_timestamp(late_time)
    return sent is not None and unsent is not None and unsent > sent


def _whole(published: Side, late: Side, *, prefer_published: bool = False) -> Outcome:
    sent_class, late_class = _class(published), _class(late)
    if sent_class == late_class == Writer.PERSON:
        late_wins = _late_newer(published.written_at, late.written_at)
    else:
        late_wins = late_class == Writer.PERSON and sent_class == Writer.FREE_JOB
    late_wins &= not prefer_published
    winner, loser = (late, published) if late_wins else (published, late)
    dropped = SideName.PUBLISHED if late_wins else SideName.LATE
    ask = bool(loser.writers & {Writer.PERSON, Writer.HAND})
    marker = JobMarker(dropped, loser.job_run)
    redo_job = (_only_jobs(published) and _only_jobs(late)) or prefer_published
    return Outcome(
        winner.record,
        dropped=frozenset({dropped}),
        asks=(Ask(dropped, loser.record),) if ask else (),
        redo=(marker,) if redo_job or Writer.FREE_JOB in loser.writers else (),
        reapply_paid_answer=(marker,) if not redo_job and dropped == SideName.LATE and Writer.PAID_JOB in loser.writers else (),
    )


def _ordinary(
    values: _FieldValues,
    published: Side,
    late: Side,
    *,
    prefer_published: bool = False,
    attachment_name: str | None = None,
) -> _MergedField:
    sent, unsent = values.published, values.late
    if any(unsent == value for value in (sent, values.base)):
        return _MergedField(sent)
    if sent == values.base:
        return _MergedField(unsent)
    late_wins = not prefer_published and _late_newer(
        published.field_times.get(values.name, published.written_at), late.field_times.get(values.name, late.written_at)
    )
    dropped, side, value = (SideName.PUBLISHED, published, sent) if late_wins else (SideName.LATE, late, unsent)
    ask = Ask(dropped, side.record, values.name, None if value is _ABSENT else value, attachment_name, value_present=value is not _ABSENT)
    return _MergedField(unsent if late_wins else sent, (ask,), clash=True)


def _merge_field(
    values: _FieldValues,
    published: Side,
    late: Side,
    set_fields: Collection[str],
) -> _MergedField:
    if values.name in {"created", "updated"}:
        return _MergedField(_timestamp_extreme(values))
    if values.published == values.late or any(values.base == side for side in (values.published, values.late)):
        return _ordinary(values, published, late)
    if values.name == "attachments":
        return _attachments(values, published, late)
    if values.name == "aspects" or values.name in set_fields:
        return _members(values, published, late)
    return _ordinary(values, published, late)


def _timestamp_extreme(values: _FieldValues) -> object:
    sent, unsent = values.published, values.late
    if sent is _ABSENT:
        return unsent
    if unsent is _ABSENT:
        return sent
    if sent is None:
        return unsent
    if unsent is None:
        return sent
    sent_time, late_time = parse_timestamp(sent), parse_timestamp(unsent)
    if sent_time is None or late_time is None:
        return sent
    late_wins = late_time < sent_time if values.name == "created" else late_time > sent_time
    return unsent if late_wins else sent


def _members(values: _FieldValues, published: Side, late: Side) -> _MergedField:
    old, left, right = _member_list(values.base), _member_list(values.published), _member_list(values.late)
    if old is None or left is None or right is None:
        return _ordinary(values, published, late)
    result: list[object] = []
    for member in [*left, *right]:
        if member not in result and (member not in old or (member in left and member in right)):
            result.append(member)
    return _MergedField(result)


def _member_list(value: object) -> list[object] | None:
    if value is _ABSENT:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=repr)
    return None


def _attachment_map(value: object) -> dict[str, Mapping[object, object]] | None:
    if value is _ABSENT:
        return {}
    if not isinstance(value, list):
        return None
    entries: dict[str, Mapping[object, object]] = {}
    items: list[object] = value
    for item in items:
        if not isinstance(item, Mapping):
            return None
        entry: Mapping[object, object] = item
        name = entry.get("name")
        if not isinstance(name, str) or name in entries:
            return None
        entries[name] = entry
    return entries


def _attachments(values: _FieldValues, published: Side, late: Side) -> _MergedField:
    old, left, right = _attachment_map(values.base), _attachment_map(values.published), _attachment_map(values.late)
    if old is None or left is None or right is None:
        return _ordinary(values, published, late)
    entries: list[object] = []
    asks: list[Ask] = []
    clash = False
    for name in dict.fromkeys([*old, *left, *right]):
        sent_entry, late_entry = left.get(name), right.get(name)
        different_hash = sent_entry is not None and late_entry is not None and sent_entry.get("sha256") != late_entry.get("sha256")
        merged = _ordinary(
            _FieldValues("attachments", old.get(name, _ABSENT), left.get(name, _ABSENT), right.get(name, _ABSENT)),
            published,
            late,
            prefer_published=different_hash,
            attachment_name=name,
        )
        if merged.value is not _ABSENT:
            entries.append(merged.value)
        asks.extend(merged.asks)
        clash |= merged.clash
    return _MergedField(entries, tuple(asks), clash)
