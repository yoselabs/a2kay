from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from a2kay.core.record_merge import Field, Side, SideName, Writer, merge_record
from a2kay.services.files.placement import RETIRED_IDS, union_retired
from a2kay.services.files.renumber import Reservations, renumber_collisions
from a2kay.services.history.sync import paths, recovery, snapshots
from a2kay.services.history.sync.notices import Notice
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType
    from a2kay.vaultfiles.identity import FileIdentity


class OwnerRequiredError(ValueError):
    def __init__(self, message: str, paths: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.paths = paths


@dataclass(frozen=True)
class MergeHistory:
    published: Mapping[str, Side]
    late: Mapping[str, Side]
    created_runs: Mapping[str, str | None] = field(default_factory=dict)
    reserved: Reservations = field(default_factory=Reservations)


@dataclass(frozen=True)
class MergePlan:
    resolutions: dict[str, bytes | None]
    asks: tuple[Notice, ...] = ()
    needs_owner: bool = False
    reason: str | None = None
    changed: tuple[str, ...] = ()
    sources: tuple[dict[str, str], ...] = ()


def _retired(old: bytes | None, sent: bytes | None, unsent: bytes | None) -> bytes:
    try:
        return union_retired(old, sent, unsent)
    except ValueError as exc:
        raise OwnerRequiredError(str(exc), (RETIRED_IDS,)) from exc


def plan(
    base: Mapping[str, bytes],
    published: Mapping[str, bytes],
    late: Mapping[str, bytes],
    *,
    schemas: Mapping[str, EntityType],
    history: MergeHistory,
) -> MergePlan:
    try:
        prepared = _prepare(base, published, late, schemas, history)
    except ValueError:
        prepared = _recover_preparation(base, published, late, schemas, history)
    try:
        prepared.resolve_paths()
        prepared.drop_followups()
        prepared.validate()
    except OwnerRequiredError as exc:
        return MergePlan({}, needs_owner=True, reason=str(exc))
    changed = tuple(sorted(path for path in late.keys() | prepared.candidate.keys() if late.get(path) != prepared.candidate.get(path)))
    return MergePlan(prepared.resolutions, tuple(prepared.notices), changed=changed, sources=prepared.sources)


@dataclass
class _Plan:
    base: Mapping[str, bytes]
    published: Mapping[str, bytes]
    original: Mapping[str, bytes]
    late: dict[str, bytes]
    schemas: Mapping[str, EntityType]
    sent_sides: Mapping[str, Side]
    late_sides: Mapping[str, Side]
    original_paths: dict[str, str]
    created_runs: Mapping[str, str | None]
    validator: ValidationService
    sources: tuple[dict[str, str], ...]
    candidate: dict[str, bytes] = field(default_factory=dict)
    notices: list[Notice] = field(default_factory=list)
    dropped_runs: set[str] = field(default_factory=set)
    resolutions: dict[str, bytes | None] = field(default_factory=dict)
    recovery_groups: dict[str, set[str]] | None = None

    def resolve_paths(self) -> None:
        for path in sorted(self.base.keys() | self.published.keys() | self.original.keys() | self.late.keys()):
            try:
                result = self.resolve_path(path)
            except OwnerRequiredError:
                raise
            except ValueError:
                result = self.preserve_path(path, "The two edits to this record could not be combined safely")
            if result is not None:
                self.candidate[path] = result
            self.resolutions[path] = result
        for source in self.sources:
            for old in source.values():
                if old not in self.candidate:
                    self.resolutions[old] = None

    def resolve_path(self, path: str) -> bytes | None:
        old, sent, unsent = self.base.get(path), self.published.get(path), self.late.get(path)
        if path == RETIRED_IDS:
            return _retired(old, sent, unsent)
        if sent == old or unsent in {sent, old}:
            return unsent if sent == old else sent
        if path.startswith((".a2kay/", "ontology/")):
            msg = f"owner must reconcile settings on both sides: {path}"
            raise OwnerRequiredError(msg)
        held = next((found for data in (sent, unsent, old) if (found := snapshots.identity(path, data, self.schemas)) is not None), None)
        if held is not None:
            return self.resolve_record(path, held)
        if _binary(old, sent, unsent):
            self.notices.append(
                Notice(
                    path=path,
                    reason="Both machines changed this file's contents; the published version was kept",
                    side="late",
                    content=unsent,
                    source_path=self.sources[2].get(path, path),
                )
            )
            return sent
        if old is None and sent is not None and unsent is not None:
            side = self.late_sides.get(path)
            if side is not None and side.writers and side.writers <= {Writer.FREE_JOB, Writer.PAID_JOB}:
                return sent
        return self.preserve_path(path, "Both machines changed this file; the published version was kept")

    def resolve_record(self, path: str, held: FileIdentity) -> bytes | None:
        old, sent, unsent = self.base.get(path), self.published.get(path), self.late.get(path)
        if any(data is not None and snapshots.record(data) is None for data in (old, sent, unsent)):
            return self.preserve_path(path, "This record contains bytes that cannot be read as text; the published version was kept")
        origin = self.original_paths.get(path, path)
        sent_side = self.sent_sides.get(path, Side(snapshots.record(sent), frozenset(), None))
        late_side = self.late_sides.get(origin, Side(snapshots.record(unsent), frozenset(), None))
        sent_side = replace(sent_side, record=snapshots.record(sent))
        late_side = replace(late_side, record=snapshots.record(unsent))
        if any(side.record != snapshots.record(old) and not side.writers for side in (sent_side, late_side)):
            return self.preserve_path(path, "The writer of a changed record could not be identified; the published version was kept")
        outcome = merge_record(
            snapshots.record(old),
            sent_side,
            late_side,
            set_fields={spec.name for spec in self.schemas[held.type].fields if spec.is_set},
            problems=lambda value: snapshots.problems(value, held.type, self.validator),
        )
        if outcome.needs_owner:
            msg = f"owner must reconcile record: {path}"
            raise OwnerRequiredError(msg)
        job_writers = {Writer.FREE_JOB, Writer.PAID_JOB}
        for ask in outcome.asks:
            rule_fallback = (
                old is not None
                and ask.field is None
                and sent is not None
                and unsent is not None
                and not ((sent_side.writers | late_side.writers) & job_writers)
            )
            self.notices.append(
                Notice(
                    path=path,
                    reason=(
                        "The combined record would break its kind's rules; the newest complete version was kept"
                        if rule_fallback
                        else "The edits could not both stand; the other complete version of this record is kept here"
                    ),
                    side=ask.side.value,
                    content=sent if ask.side == SideName.PUBLISHED else unsent,
                    field=ask.field.value if isinstance(ask.field, Field) else ask.field,
                    value_present=ask.value_present,
                )
            )
        markers = (*outcome.redo, *outcome.reapply_paid_answer)
        if SideName.LATE in outcome.dropped and outcome.record == sent_side.record and markers and late_side.job_run is not None:
            self.dropped_runs.add(late_side.job_run)
        if outcome.record == sent_side.record:
            return sent
        if outcome.record == late_side.record:
            return unsent
        return snapshots.dump(outcome.record, sent)

    def drop_followups(self) -> None:
        for path, side in self.late_sides.items():
            created_run = self.created_runs.get(path)
            if path in self.base or created_run not in self.dropped_runs or side.record is None:
                continue
            destination = next((new for new, old in self.original_paths.items() if old == path), path)
            if side.writers & {Writer.PERSON, Writer.HAND} or destination in self.published:
                self.restore_owned({destination}, "Someone edited a record created by a job whose result was dropped")
                continue
            self.candidate.pop(destination, None)
            self.resolutions[destination] = None

    def validate(self) -> None:
        repeated = recovery.duplicates(self.candidate, self.published, self.schemas)
        if repeated:
            self.restore_owned(repeated, "Two files would have the same record identity; the published record was kept")
        _ = paths.identities(self.candidate, self.schemas)
        broken = snapshots.deleted_links((self.base, self.published, self.original), self.candidate, self.schemas)
        if broken:
            self.restore_owned({item.partition(": ")[0] for item in broken}, "This edit links to a record deleted on the other machine")
        for path, data in list(self.candidate.items()):
            if self.candidate.get(path) != data:
                continue
            try:
                self.validate_record(path, data)
            except ValueError:
                self.restore_owned({path}, "The attachment details and saved file contents disagree; both versions are kept")

    def validate_record(self, path: str, data: bytes) -> None:
        held = snapshots.identity(path, data, self.schemas)
        if held is None:
            return
        attachments = snapshots.attachment_problems(self.candidate, self.schemas, record_paths={path})
        if attachments:
            self.restore_owned({path}, "The attachment details and saved file contents disagree; both versions are kept")
            return
        if data in {self.base.get(path), self.published.get(path), self.original.get(path), self.late.get(path)}:
            return
        value = snapshots.record(data)
        if value is None:
            self.restore({path}, "The combined record could not be read; the published version was kept")
            return
        existing = {
            problem
            for previous in (self.base.get(path), self.published.get(path), self.original.get(path))
            if (prior := snapshots.record(previous)) is not None
            for problem in snapshots.problems(prior, held.type, self.validator)
        }
        if set(snapshots.problems(value, held.type, self.validator)) - existing:
            self.restore({path}, "The combined record breaks its kind's rules; the published version was kept")

    def restore_owned(self, affected: set[str], reason: str) -> None:
        if self.recovery_groups is None:
            self.recovery_groups = {
                path: group
                for group in recovery.groups((self.base, self.published, self.original, self.candidate), self.schemas)
                for path in group
            }
        restored: set[str] = set()
        for path in sorted(affected):
            if path not in restored:
                group = self.recovery_groups.get(path, {path})
                self.restore(group, reason)
                restored.update(group)

    def preserve_path(self, path: str, reason: str) -> bytes | None:
        origin = self.original_paths.get(path, self.sources[2].get(path, path))
        self.notices.append(Notice(path=path, reason=reason, side="late", content=self.original.get(origin), source_path=origin))
        return self.published.get(path)

    def restore(self, affected: set[str], reason: str) -> None:
        for path in sorted(affected):
            value = self.preserve_path(path, reason)
            self.resolutions[path] = value
            if value is None:
                self.candidate.pop(path, None)
            else:
                self.candidate[path] = value


def _recover_preparation(
    base: Mapping[str, bytes],
    published: Mapping[str, bytes],
    original: Mapping[str, bytes],
    schemas: Mapping[str, EntityType],
    history: MergeHistory,
) -> _Plan:
    working = dict(published)
    held: list[Notice] = []
    prepared = _prepare(base, published, working, schemas, history)
    for group in recovery.groups((base, published, original), schemas):
        changed = {path for path in group if original.get(path) != base.get(path)}
        if not changed:
            continue
        trial = dict(working)
        for path in changed:
            if path in original:
                trial[path] = original[path]
            else:
                trial.pop(path, None)
        try:
            candidate = _prepare(base, published, trial, schemas, history)
        except ValueError:
            held.extend(
                recovery.notices(
                    group & (original.keys() | base.keys()),
                    original,
                    "These records or their links could not be moved or renumbered safely; the published versions were kept",
                )
            )
        else:
            working, prepared = trial, candidate
    prepared.original = original
    prepared.notices.extend(held)
    return prepared


def _prepare(
    base: Mapping[str, bytes],
    published: Mapping[str, bytes],
    original: Mapping[str, bytes],
    schemas: Mapping[str, EntityType],
    history: MergeHistory,
) -> _Plan:
    moved = renumber_collisions(
        {p: snapshots.decoded(v) for p, v in base.items()},
        {p: snapshots.decoded(v) for p, v in published.items()},
        {p: snapshots.decoded(v) for p, v in original.items()},
        schemas,
        reserved=history.reserved,
    )
    late = {p: data for p, value in moved.files.items() if (data := snapshots.encoded(value)) is not None}
    original_identities = {
        held.uri.anchor: path for path, data in original.items() if (held := snapshots.identity(path, data, schemas)) is not None
    }
    reverse_renames = {new: old for old, new in moved.renames}
    original_paths = {
        path: original_identities[reverse_renames.get(held.uri.anchor, held.uri.anchor)]
        for path, data in late.items()
        if (held := snapshots.identity(path, data, schemas)) is not None
    }
    aligned = paths.align(base, published, late, schemas)
    before, sent, unsent = aligned.files
    return _Plan(
        before,
        sent,
        original,
        unsent,
        schemas,
        {new: history.published[old] for new, old in aligned.sources[1].items() if old in history.published},
        history.late,
        {new: original_paths[old] for new, old in aligned.sources[2].items() if old in original_paths},
        history.created_runs,
        ValidationService(schemas=schemas),
        aligned.sources,
        notices=list(aligned.notices),
    )


def _binary(*values: bytes | None) -> bool:
    return any(
        isinstance(snapshots.decoded(value), bytes) or (value is not None and value.startswith(b"version https://git-lfs.github.com/spec/"))
        for value in values
    )
