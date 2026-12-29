from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256

import pytest

from a2kay.core.record_merge import Side, Writer
from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.history.sync import records, snapshots

_SCHEMAS = {
    "note": EntityType(
        name="note",
        id=IdSpec(type="number"),
        file_pattern="Notes/{id}.md",
        shape="leaf",
        fields=(FieldSpec(name="title", type="string"), FieldSpec(name="tags", type="set[string]")),
    ),
}
_BASE = b"---\n# publication notes\ntitle: 'Harbor' # chosen title\ntags: []\n---\nPlan\n"
_PATH = "Notes/1.md"


def _side(data: bytes | None, *, job: str | None = None) -> Side:
    return Side(
        snapshots.record(data),
        frozenset({Writer.PAID_JOB if job else Writer.PERSON}),
        datetime(2026, 12, 29, tzinfo=UTC),
        job_run=job,
    )


def _plan(base: dict[str, bytes], published: dict[str, bytes], late: dict[str, bytes]) -> records.MergePlan:
    return records.plan(
        base,
        published,
        late,
        schemas=_SCHEMAS,
        history=records.MergeHistory(
            published={path: _side(published.get(path)) for path in base.keys() | published.keys()},
            late={path: _side(late.get(path)) for path in base.keys() | late.keys()},
        ),
    )


@pytest.mark.parametrize("moving", ["published", "late", "both"])
@pytest.mark.parametrize("container", [False, True])
def test_moves_follow_identity_and_keep_children_and_attachments(moving: str, container: bool) -> None:
    schema = EntityType(
        name="note",
        id=IdSpec(type="given"),
        file_pattern="Notes/{slug}/README.md" if container else "Notes/{slug}.md",
        shape="container" if container else "leaf",
        fields=_SCHEMAS["note"].fields,
    )
    suffix = "/README.md" if container else ".md"
    old = "Notes/original" + suffix
    sent = "Notes/published" + suffix if moving != "late" else old
    unsent = "Notes/local" + suffix if moving != "published" else old
    target = sent if sent != old else unsent
    data = _BASE.replace(b"title:", b"id: 1\ntype: note\ntitle:")

    def files(path: str, content: bytes) -> dict[str, bytes]:
        root = path.removesuffix(suffix)
        attachments = root + ("/attachments" if container else ".attachments")
        out = {path: content, attachments + "/chart.bin": b"\0chart"}
        if container:
            out[root + "/child.txt"] = b"child text"
        return out

    published = files(sent, data.replace(b"Harbor", b"Pier"))
    late = files(unsent, data.replace(b"Plan", b"Late plan"))
    result = records.plan(
        files(old, data),
        published,
        late,
        schemas={"note": schema},
        history=records.MergeHistory(
            {sent: _side(published[sent])},
            {unsent: _side(late[unsent])},
        ),
    )

    assert not result.needs_owner, result.reason
    final = {path: value for path, value in result.resolutions.items() if value is not None}
    assert final == files(target, data.replace(b"Harbor", b"Pier").replace(b"Plan", b"Late plan"))
    if moving == "both":
        assert any(ask.field == "path" and unsent in ask.reason and ask.content == late[unsent] for ask in result.asks)
    else:
        assert not result.asks


def test_moved_attachment_conflicts_preserve_the_original_late_source() -> None:
    schema = EntityType(name="note", id=IdSpec(type="given"), file_pattern="Notes/{slug}.md", shape="leaf")
    data = _BASE.replace(b"title:", b"id: 1\ntitle:")
    result = records.plan(
        {"Notes/original.md": data, "Notes/original.attachments/chart.bin": b"\0base"},
        {"Notes/moved.md": data, "Notes/moved.attachments/chart.bin": b"\0published"},
        {"Notes/original.md": data, "Notes/original.attachments/chart.bin": b"\0late"},
        schemas={"note": schema},
        history=records.MergeHistory({}, {}),
    )

    assert not result.needs_owner, result.reason
    assert result.resolutions["Notes/moved.attachments/chart.bin"] == b"\0published"
    assert result.resolutions["Notes/original.attachments/chart.bin"] is None
    assert result.asks[0].content == b"\0late"
    assert result.asks[0].source_path == "Notes/original.attachments/chart.bin"


@pytest.mark.parametrize("winner", ["published", "late"])
def test_a_whole_side_is_kept_byte_for_byte(winner: str) -> None:
    changed = _BASE.replace(b"Plan", b"New plan").replace(b"tags: []", b"tags: [one,  two]").replace(b"\n", b"\r\n")
    other = _BASE.replace(b"# publication notes", b"# other formatting")
    published, late = (changed, other) if winner == "published" else (other, changed)

    result = _plan({_PATH: _BASE}, {_PATH: published}, {_PATH: late})

    assert not result.needs_owner
    assert result.resolutions[_PATH] == changed
    assert not result.asks


def test_mixed_fields_keep_the_published_document_comments_order_and_quotes() -> None:
    published = _BASE.replace(b"Harbor", b"Pier")
    late = _BASE.replace(b"Plan", b"Late plan")

    result = _plan({_PATH: _BASE}, {_PATH: published}, {_PATH: late})

    assert not result.needs_owner
    assert result.resolutions[_PATH] == published.replace(b"Plan", b"Late plan")
    assert published == _BASE.replace(b"Harbor", b"Pier")


def test_set_changes_and_a_scalar_removal_keep_the_published_comments() -> None:
    base = _BASE.replace(b"tags: []", b"status: pending # state\ntags: [] # labels")
    published = base.replace(b"tags: []", b"tags: [published]")
    late = base.replace(b"status: pending # state\n", b"").replace(b"tags: []", b"tags: [late]")

    result = _plan({_PATH: base}, {_PATH: published}, {_PATH: late})

    assert not result.needs_owner
    data = result.resolutions[_PATH]
    assert data is not None
    assert b"# publication notes" in data
    assert b"title: 'Harbor' # chosen title" in data
    assert b"tags: [published, late] # labels" in data
    assert b"status:" not in data


def test_a_conflict_returns_the_lost_bytes_in_an_ask() -> None:
    published, late = (_BASE.replace(b"Plan", body) for body in (b"Published plan", b"Late plan"))

    result = _plan({_PATH: _BASE}, {_PATH: published}, {_PATH: late})

    assert not result.needs_owner
    assert result.resolutions[_PATH] == published
    assert result.asks[0].content == late


def test_plain_file_clashes_keep_published_bytes_and_hold_the_late_file() -> None:
    result = _plan(
        {_PATH: _BASE, "settings.txt": b"base"},
        {_PATH: _BASE.replace(b"Plan", b"Published"), "settings.txt": b"published"},
        {_PATH: _BASE.replace(b"Plan", b"Late"), "settings.txt": b"late"},
    )

    assert not result.needs_owner
    assert result.resolutions["settings.txt"] == b"published"
    assert any(notice.path == "settings.txt" and notice.content == b"late" for notice in result.asks)


@pytest.mark.parametrize("missing", [False, True])
def test_attachment_metadata_cannot_point_to_different_or_missing_bytes(missing: bool) -> None:
    data = b"\0late"
    title_edit = _BASE.replace(b"Harbor", b"Pier")
    metadata = (
        b"attachments:\n  - name: chart.bin\n    sha256: "
        + sha256(data).hexdigest().encode()
        + b"\n    size: 5\n    role: source\n    media_type: application/octet-stream\n"
    )
    late = _BASE.replace(b"tags: []\n", b"tags: []\n" + metadata)
    binary = {} if missing else {"Notes/1.attachments/chart.bin": b"\0published"}

    result = _plan({_PATH: _BASE}, {_PATH: title_edit, **binary}, {_PATH: late})

    assert not result.needs_owner
    assert result.resolutions[_PATH] == title_edit
    assert any(notice.path == _PATH and notice.content == late for notice in result.asks)


@pytest.mark.parametrize("lfs", [False, True])
def test_attachment_metadata_accepts_matching_raw_bytes_and_lfs_objects(lfs: bool) -> None:
    data = b"\0late"
    digest = sha256(data).hexdigest().encode()
    content = b"version https://git-lfs.github.com/spec/v1\noid sha256:" + digest + b"\nsize 5\n" if lfs else data
    metadata = (
        b"attachments:\n  - name: chart.bin\n    sha256: "
        + digest
        + b"\n    size: 5\n    role: source\n    media_type: application/octet-stream\n"
    )
    published = _BASE.replace(b"tags: []\n", b"tags: []\n" + metadata)
    binary = {"Notes/1.attachments/chart.bin": content}

    result = _plan({_PATH: _BASE}, {_PATH: published, **binary}, {_PATH: _BASE.replace(b"Plan", b"Late plan")})

    assert not result.needs_owner
    assert result.resolutions["Notes/1.attachments/chart.bin"] == content
    assert result.resolutions[_PATH] == published.replace(b"Plan", b"Late plan")


def test_renumbering_keeps_both_records_and_their_binary_attachments() -> None:
    published = {_PATH: _BASE, "Notes/1.attachments/chart.bin": b"\0published"}
    late = {_PATH: _BASE.replace(b"Plan", b"Late [[note/1]]"), "Notes/1.attachments/chart.bin": b"\0late"}

    result = _plan({}, published, late)

    assert not result.needs_owner
    assert result.resolutions[_PATH] == _BASE
    assert result.resolutions["Notes/2.md"] == _BASE.replace(b"Plan", b"Late [[note/2]]")
    assert result.resolutions["Notes/2.attachments/chart.bin"] == b"\0late"


def test_a_dropped_job_followup_with_a_later_paid_job_edit_is_silently_dropped() -> None:
    published = _BASE.replace(b"Plan", b"Published plan")
    late = _BASE.replace(b"Plan", b"Job plan")
    result = records.plan(
        {_PATH: _BASE},
        {_PATH: published},
        {_PATH: late, "Notes/2.md": _BASE},
        schemas=_SCHEMAS,
        history=records.MergeHistory(
            published={_PATH: _side(published)},
            late={_PATH: _side(late, job="first"), "Notes/2.md": _side(_BASE, job="second")},
            created_runs={"Notes/2.md": "first"},
        ),
    )

    assert not result.needs_owner
    assert result.resolutions["Notes/2.md"] is None
    assert not result.asks


def test_unknown_writers_preserve_the_late_record_and_keep_the_published_record() -> None:
    result = records.plan(
        {_PATH: _BASE},
        {_PATH: _BASE.replace(b"Plan", b"Published")},
        {_PATH: _BASE.replace(b"Plan", b"Late")},
        schemas=_SCHEMAS,
        history=records.MergeHistory(published={}, late={}),
    )

    assert not result.needs_owner
    assert result.resolutions[_PATH] == _BASE.replace(b"Plan", b"Published")
    assert result.asks[0].content == _BASE.replace(b"Plan", b"Late")
    assert "writer" in result.asks[0].reason
