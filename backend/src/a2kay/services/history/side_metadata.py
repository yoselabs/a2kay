from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core.entity import parse_timestamp
from a2kay.core.record_merge import Field, Record, Side, Writer
from a2kay.core.writes.read_only import SYNC_PRINCIPAL

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime


@dataclass(frozen=True)
class RecordCommit:
    at: datetime
    trailers: tuple[tuple[str, str], ...]
    record: Record | None
    changed_fields: frozenset[str | Field] | None = None


def derive_side(path: str, base: Record | None, commits_oldest_first: Sequence[RecordCommit]) -> Side:
    previous = base
    writers: set[Writer] = set()
    written_at: datetime | None = None
    field_times: dict[str | Field, datetime | None] = {}
    job_run: str | None = None
    job_names: set[str] = set()
    for commit in commits_oldest_first:
        changed = changed_fields(previous, commit.record) if commit.changed_fields is None else commit.changed_fields
        previous = commit.record
        if not changed:
            continue
        trailers = dict(commit.trailers)
        principal = trailers.get("A2kay-Principal", "")
        if principal == SYNC_PRINCIPAL:
            continue
        run = trailers.get("A2kay-Job-Run") or None
        if principal.startswith("job:") or run is not None:
            writer = Writer.FREE_JOB if trailers.get("A2kay-Job-Paid") == "no" else Writer.PAID_JOB
            job_run = run
            if principal.startswith("job:"):
                job_names.add(principal.removeprefix("job:"))
        else:
            writer = Writer.HAND if principal == "fs" else Writer.PERSON
        writers.add(writer)
        at = _edited_at(path, commit) if writer == Writer.HAND else parse_timestamp(commit.at)
        if at is not None and (written_at is None or at > written_at):
            written_at = at
        field_times.update(dict.fromkeys(changed, at))
    return Side(previous, frozenset(writers), written_at, field_times, job_run, frozenset(job_names))


def changed_fields(before: Record | None, after: Record | None) -> set[str | Field]:
    old = before.fields if before is not None else {}
    new = after.fields if after is not None else {}
    changed: set[str | Field] = {name for name in old.keys() | new.keys() if old.get(name) != new.get(name)}
    if (before.body if before is not None else None) != (after.body if after is not None else None):
        changed.add(Field.BODY)
    return changed


def _edited_at(path: str, commit: RecordCommit) -> datetime | None:
    for key, value in reversed(commit.trailers):
        if key == "A2kay-Edited-At":
            rel, separator, stamp = value.rpartition(" ")
            if separator and rel == path:
                return parse_timestamp(stamp)
    return None
