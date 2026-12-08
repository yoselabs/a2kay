"""The bundled import-calls job: reading a recorder transcript, and filing one file through a ctx.

The scenarios in `tests/usecases/jobs/import_recorded_calls.feature` run the job over the real routers;
here are the reader's edges (front matter spellings, calendar choice) and the single-file entry a
watcher will call. All text is fictional: Robin Vale, Sam, Acme, Contoso.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, override

import pytest

from a2kay.bootstrap.jobs import import_calls as job
from a2kay.core.typed_errors import InvalidArgumentError, NotFoundError
from a2kay.wire.models import Attach, AttachmentInfo, CreateResult, EdgeRow, EntityMeta, EntityRead, EntityRow, FindPage
from tests._helpers import FakeCtxBase, as_map, maps

if TYPE_CHECKING:
    from pathlib import Path

    from page_tsv import Page


def recording(*, status: str = "ok", recorded_at: str = "'2026-10-06T10:00:00Z'", calendar: str = "calendar: []", extra: str = "") -> str:
    return (
        "---\ntranscript_version: 2\nkind: call\nsession_id: 2026-10-06_10-00-00Z\n"
        f"recorded_at: {recorded_at}\ntz: UTC\nstatus: {status}\n"
        "audio:\n  mic: 2026-10-06_10-00-00Z_mic.wav\n  system: null\n  duration_sec: 1800\n"
        f"speakers:\n  me: microphone\n  others: system\n{calendar}\n"
        "transcribed_at: '2026-10-06T11:00:00Z'\ntranscriber: parakeet\ntranscriber_runtime: fluidaudio\n"
        f"{extra}---\n\n[00:04] others: Sam here.\n"
    )


class _Graph:
    """``find`` over the held conversations' attachment hashes, a page of two rows at a time; no person, no owner."""

    def __init__(self, indexed: dict[str, list[str]]) -> None:
        self.indexed = indexed
        self.queries: list[dict[str, object]] = []

    def query(self, **kwargs: object) -> FindPage:
        self.queries.append(kwargs)
        if kwargs.get("type_") != "conversation":
            return FindPage(items=[])
        refs = sorted(self.indexed)
        cursor = kwargs.get("cursor")
        start = int(cursor) if isinstance(cursor, str) and cursor else 0
        rows = [EntityRow(ref=r, fields={"attachment_sha256": self.indexed[r]}) for r in refs[start : start + 2]]
        return FindPage(items=rows, next_cursor=str(start + 2) if start + 2 < len(refs) else None)

    def backlinks(self, *, type_: str, id_: str, origin: str | None = None) -> list[dict[str, object]]:
        raise NotImplementedError

    def broken_refs(self) -> list[dict[str, object]]:
        raise NotImplementedError

    def walk(self, *, type_: str, id_: str, steps: int = 1) -> object:
        raise NotImplementedError

    def pending(self) -> list[dict[str, object]]:
        raise NotImplementedError

    def edges(self, *, edge_type: str, source_type: str | None = None, limit: int = 50, cursor: str | None = None) -> Page[EdgeRow]:
        raise NotImplementedError


class _Ctx(FakeCtxBase):
    def __init__(self, held: list[str] | None = None, indexed: dict[str, list[str]] | None = None) -> None:
        self.held = held
        self.created: list[dict[str, object]] = []
        self.reads: list[str] = []
        self.finder = _Graph(indexed or {})
        self.graph = self.finder

    @override
    def read(self, *, ref: str, section: str | None = None) -> EntityRead:
        self.reads.append(ref)
        if ref == "profile/me" or self.held is None:
            msg = "no such conversation"
            raise NotFoundError(msg)
        attachments = [AttachmentInfo(name="t.md", media_type="text/markdown", size=1, role="transcript", sha256=h) for h in self.held]
        return EntityRead(
            ref=ref, type="conversation", id=ref.split("/")[1], title="t", body="", meta=EntityMeta(version="v1", attachments=attachments)
        )

    @override
    def create(self, **kwargs: object) -> CreateResult:
        self.created.append(kwargs)
        return CreateResult(ref=f"conversation/{kwargs['id_']}", version="v1")


def test_a_recording_reads_through_unknown_keys_and_a_bare_timestamp() -> None:
    read = job.parse_recording(recording(recorded_at="2026-10-06T10:00:00Z", extra="people: [Robin Vale]\nenricher: later\n"))
    assert read.started_at == datetime(2026, 10, 6, 10, 0, tzinfo=UTC)
    assert (read.id, read.duration_sec, read.mic, read.system) == ("2026-10-06_10-00-00Z", 1800, "2026-10-06_10-00-00Z_mic.wav", None)


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("just a note\n", "does not start with ---"),
        ("---\nkind: call\n", "never closed"),
        ("---\nkind: [oops\n---\n", "not valid YAML"),
        ("---\n- a\n- b\n---\n", "not a mapping"),
        ("---\nkind: note\ntranscript_version: 2\n---\n", "not 'call'"),
        ("---\nkind: call\n---\n", "transcript_version"),
        ("---\nkind: call\ntranscript_version: 1\nrecorded_at: '2026-10-06T10:00:00Z'\n---\n", "only 2, 3, 4 and 5 are read"),
        ("---\nkind: call\ntranscript_version: 2\n---\n", "recorded_at is missing"),
        ("---\nkind: call\ntranscript_version: 2\nrecorded_at: later\n---\n", "not an ISO 8601 instant"),
    ],
)
def test_a_file_that_is_not_a_v2_recording_is_unreadable_and_says_why(text: str, why: str) -> None:
    with pytest.raises(job.UnreadableRecording, match=why):
        job.parse_recording(text)


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([], None),
        ([("Acme sync", -60, 600)], "Acme sync"),
        # The recording is 0..1800: the second meeting covers more of it.
        ([("Acme sync", -60, 300), ("Contoso review", 300, 1800)], "Contoso review"),
        # A tie goes to the first.
        ([("Acme sync", 0, 900), ("Contoso review", 900, 1800)], "Acme sync"),
        # Outside the recording altogether still names it, rather than dropping the only title.
        ([("Acme sync", 4000, 5000)], "Acme sync"),
    ],
)
def test_the_event_title_is_the_meeting_covering_most_of_the_recording(
    entries: list[tuple[str, float, float]], expected: str | None
) -> None:
    calendar = "calendar:\n" + "".join(
        f"  - title: '{t}'\n    scheduled_start_sec: {a}\n    scheduled_end_sec: {b}\n" for t, a, b in entries
    )
    assert job.covering_event(job.parse_recording(recording(calendar=calendar if entries else "calendar: []"))) == expected


def test_a_calendar_entry_without_a_title_or_offsets_is_ignored() -> None:
    calendar = "calendar:\n  - title: ''\n    scheduled_start_sec: 0\n    scheduled_end_sec: 5\n  - title: Acme sync\n  - just text"
    assert job.parse_recording(recording(calendar=calendar)).calendar == ()


def test_one_file_is_filed_with_the_transcript_attached_and_nothing_guessed(tmp_path: Path) -> None:
    path = tmp_path / "2026-10-06" / "2026-10-06_10-00-00Z.md"
    path.parent.mkdir()
    path.write_text(recording(), encoding="utf-8")
    ctx = _Ctx()
    row = job.import_call(ctx, path, folder=tmp_path)
    assert row == {"file": "2026-10-06/2026-10-06_10-00-00Z.md", "ref": "conversation/2026-10-06_10-00-00Z", "outcome": "imported"}
    (made,) = ctx.created
    fields = as_map(made["fields"])
    assert fields["trust"] == "low"
    assert not {"projects", "people", "companies", "participants"} & set(fields)
    attach = made["attach"]
    assert isinstance(attach, Attach)
    assert attach.role == "transcript"
    assert [r["file"] for r in maps(fields["records"])] == ["2026-10-06_10-00-00Z_mic.wav", "2026-10-06_10-00-00Z.md"]


def test_a_known_digest_is_unchanged_and_another_is_changed_and_neither_writes(tmp_path: Path) -> None:
    import hashlib  # noqa: PLC0415

    path = tmp_path / "r.md"
    path.write_text(recording(), encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    same, other = _Ctx(held=[digest]), _Ctx(held=["0" * 64])
    assert job.import_call(same, path)["outcome"] == "unchanged"
    assert job.import_call(other, path)["outcome"] == "changed"
    assert same.created == other.created == []


def test_a_failed_transcription_is_skipped_with_its_reason(tmp_path: Path) -> None:
    path = tmp_path / "r.md"
    path.write_text(recording(status="failed", extra="failure_reason: model_unavailable\n"), encoding="utf-8")
    ctx = _Ctx()
    assert job.import_call(ctx, path)["reason"] == "status failed (model_unavailable)"
    assert ctx.created == []


@pytest.mark.parametrize("argument", ["limit", "max_imports"])
@pytest.mark.parametrize("value", [True, -1, 1.5, "2"])
def test_a_scan_bound_is_a_nonnegative_whole_number(tmp_path: Path, argument: str, value: object) -> None:
    with pytest.raises(InvalidArgumentError, match=argument):
        job.run(_Ctx(), {"folder": str(tmp_path), argument: value})


def test_a_file_that_is_not_utf8_is_failed_not_raised(tmp_path: Path) -> None:
    path = tmp_path / "r.md"
    path.write_bytes(b"---\n\xff\xfe\n---\n")
    assert job.import_call(_Ctx(), path)["outcome"] == "failed"


def test_the_folder_is_the_argument_else_the_environment_and_a_missing_one_is_an_error_but_none_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setenv(job.CALLS_ENV, str(tmp_path))
    assert job.calls_folder({}) == tmp_path
    assert job.calls_folder({"folder": str(other)}) == other
    with pytest.raises(InvalidArgumentError, match="does not exist"):
        job.calls_folder({"folder": str(tmp_path / "nope")})
    monkeypatch.delenv(job.CALLS_ENV)
    assert job.calls_folder({"folder": "  "}) is None


def test_the_recorders_hidden_staging_folder_is_never_read(tmp_path: Path) -> None:
    for name in ("2026-10-06/a.md", ".inprogress/2026-10-06_10-00-00Z/b.md", "2026-10-05/c.md", "2026-10-05/c.json"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x", encoding="utf-8")
    assert [str(p.relative_to(tmp_path)) for p in job.recordings(tmp_path)] == ["2026-10-05/c.md", "2026-10-06/a.md"]


def test_a_v3_recording_keeps_its_diarized_tracks_as_tracks_of_the_others_and_a_v2_keeps_its_two() -> None:
    v3 = (
        recording(extra="")
        .replace("transcript_version: 2", "transcript_version: 3")
        .replace(
            "speakers:\n  me: microphone\n  others: system\n", "speakers:\n  me: microphone\n  others: system\n  S1: system\n  S2: system\n"
        )
    )
    assert job.parse_recording(v3).speakers == (
        ("me", "microphone"),
        ("others", "system audio"),
        ("S1", "system audio, a diarized track of others"),
        ("S2", "system audio, a diarized track of others"),
    )
    assert job.parse_recording(recording()).speakers == (("me", "microphone"), ("others", "system audio"))


def _folder(tmp_path: Path, count: int) -> dict[str, str]:
    """``count`` recordings a minute apart; each one's ref and the sha256 of its bytes."""
    import hashlib  # noqa: PLC0415

    shas: dict[str, str] = {}
    for minute in range(count):
        stamp = f"2026-10-06T10:{minute:02d}:00Z"
        path = tmp_path / "2026-10-06" / f"2026-10-06_10-{minute:02d}-00Z.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(recording(recorded_at=f"'{stamp}'"), encoding="utf-8")
        shas[f"conversation/2026-10-06_10-{minute:02d}-00Z"] = hashlib.sha256(path.read_bytes()).hexdigest()
    return shas


def test_a_rescan_of_recordings_whose_hash_the_index_holds_reads_none_of_them(tmp_path: Path) -> None:
    shas = _folder(tmp_path, 5)
    ctx = _Ctx(held=[], indexed={ref: [sha] for ref, sha in shas.items()})
    result = job.run(ctx, {"folder": str(tmp_path)})
    assert (result["unchanged"], result["imported"]) == (5, 0)
    assert ctx.reads == ["profile/me"]
    assert len([q for q in ctx.finder.queries if q.get("type_") == "conversation"]) == 3  # pages of two


def test_a_recording_the_index_does_not_match_is_still_read_so_nothing_is_decided_from_the_index_alone(tmp_path: Path) -> None:
    """A different hash (re-transcribed), a ref the index lacks (not yet indexed, or withheld), a split copy whose hash is
    only in ``records``: each is read, and the read decides, as before."""
    shas = _folder(tmp_path, 3)
    refs = sorted(shas)
    other, missing, same = refs
    ctx = _Ctx(held=[shas[missing], shas[same]], indexed={other: ["0" * 64], same: [shas[same]]})
    result = job.run(ctx, {"folder": str(tmp_path)})
    outcomes = {r["ref"]: r["outcome"] for r in maps(result["results"])}
    assert outcomes == {other: "changed", missing: "unchanged", same: "unchanged"}
    assert ctx.reads == ["profile/me", other, missing]
    assert ctx.created == []


def test_a_v4_recording_keeps_p_tracks_and_reads_the_people_map_as_names_by_track() -> None:
    v4 = (
        recording(extra="people:\n  P20: Dana Reyes\n  P41: ''\n  P99: Not A Track\n")
        .replace("transcript_version: 2", "transcript_version: 4")
        .replace("others: system\n", "others: system\n  P20: system\n  P41: system\n", 1)
    )
    parsed = job.parse_recording(v4)
    assert [label for label, _ in parsed.speakers] == ["me", "others", "P20", "P41"]
    assert parsed.named == (("P20", "Dana Reyes"), ("P99", "Not A Track"))  # read, then unused: P99 is no track here
    assert job.parse_recording(recording(extra="people: [Robin Vale]\n")).named == ()


def test_a_named_track_gets_the_one_person_of_that_name_and_nothing_else_does(tmp_path: Path) -> None:
    v4 = recording(extra="people:\n  P20: Dana Reyes\n  P41: Twin Name\n").replace("transcript_version: 2", "transcript_version: 4")
    v4 = v4.replace("others: system\n", "others: system\n  P20: system\n  P41: system\n", 1)
    path = tmp_path / "x.md"
    path.write_text(v4, encoding="utf-8")
    ctx = _Ctx()
    people = {"dana reyes": "person/dana-reyes"}
    assert job.import_call(ctx, path, people=people)["outcome"] == "imported"
    speakers = maps(as_map(ctx.created[0]["fields"])["speakers"])
    assert [s.get("person") for s in speakers] == [None, None, "[[person/dana-reyes]]", None]


def test_a_v5_people_map_names_only_the_calendar_sourced_tracks() -> None:
    v5 = recording(
        extra="people:\n  P20: Dana Reyes\n  P41: I'm\n  P42: Robin Vale\npeople_source:\n  P20: calendar\n  P41: hint\n"
    ).replace("transcript_version: 2", "transcript_version: 5")
    assert job.parse_recording(v5).named == (("P20", "Dana Reyes"),)  # a hint, or no source, names no track


def test_an_unsupported_version_is_failed_with_a_cause_and_its_number(tmp_path: Path) -> None:
    path = tmp_path / "x.md"
    path.write_text(recording().replace("transcript_version: 2", "transcript_version: 6"), encoding="utf-8")
    row = job.import_call(_Ctx(), path, folder=tmp_path)
    assert row == {
        "file": "x.md",
        "outcome": "failed",
        "reason": "transcript_version is 6; only 2, 3, 4 and 5 are read",
        "cause": "unsupported_transcript_version",
        "transcript_version": 6,
    }
