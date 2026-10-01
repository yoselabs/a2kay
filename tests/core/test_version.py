"""Tests for content-hash version tokens + optimistic-concurrency (ADR 0020)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core import frontmatter_io
from a2kay.core.document import Document
from a2kay.core.typed_errors import VersionConflictError
from a2kay.core.version import (
    compute_version,
    version_of_file,
    write_with_precondition,
)

if TYPE_CHECKING:
    from pathlib import Path


def _doc(fm: dict, body: str = "body\n") -> Document:
    return Document(frontmatter=dict(fm), body=body)


def test_version_is_64_char_hex() -> None:
    v = compute_version(_doc({"id": "1", "title": "X"}))
    assert len(v) == 64
    assert all(c in "0123456789abcdef" for c in v)


def test_version_stable_across_no_op() -> None:
    doc = _doc({"id": "1", "title": "X"})
    assert compute_version(doc) == compute_version(_doc({"id": "1", "title": "X"}))


def test_frontmatter_key_reorder_yields_same_token() -> None:
    a = compute_version(_doc({"id": "1", "title": "X", "status": "open"}))
    b = compute_version(_doc({"status": "open", "title": "X", "id": "1"}))
    assert a == b


def test_body_line_ending_normalization() -> None:
    lf = compute_version(_doc({"id": "1"}, body="a\nb\n"))
    crlf = compute_version(_doc({"id": "1"}, body="a\r\nb\r\n"))
    trailing = compute_version(_doc({"id": "1"}, body="a\nb\n\n\n"))
    assert lf == crlf == trailing


def test_content_change_changes_token() -> None:
    assert compute_version(_doc({"id": "1"}, body="a\n")) != compute_version(_doc({"id": "1"}, body="b\n"))


def test_matching_precondition_writes_and_returns_new_version(tmp_path: Path) -> None:
    path = tmp_path / "e.md"
    frontmatter_io.write(path, _doc({"id": "1", "status": "open"}))
    expected = version_of_file(path)

    def merge(cur: Document) -> Document:
        return Document(frontmatter={**cur.frontmatter, "status": "closed"}, body=cur.body)

    outcome = write_with_precondition(path, merge=merge, if_version=expected)
    assert frontmatter_io.read(path).frontmatter["status"] == "closed"
    assert outcome.version == version_of_file(path)
    assert outcome.version != expected


def test_no_precondition_is_last_write_wins(tmp_path: Path) -> None:
    path = tmp_path / "e.md"
    frontmatter_io.write(path, _doc({"id": "1", "status": "open"}))

    def merge(cur: Document) -> Document:
        return Document(frontmatter={**cur.frontmatter, "status": "x"}, body=cur.body)

    outcome = write_with_precondition(path, merge=merge, if_version=None)
    assert frontmatter_io.read(path).frontmatter["status"] == "x"
    assert outcome.version == version_of_file(path)


def test_stale_precondition_is_refused_and_preserves_canonical(tmp_path: Path) -> None:
    path = tmp_path / "e.md"
    frontmatter_io.write(path, _doc({"id": "1", "status": "open"}, body="other-writer-content\n"))
    canonical_before = path.read_text(encoding="utf-8")

    def merge(cur: Document) -> Document:
        return Document(frontmatter={**cur.frontmatter, "status": "mine"}, body="my-content\n")

    with pytest.raises(VersionConflictError) as exc:
        write_with_precondition(path, merge=merge, if_version="deadbeef" * 8)

    assert path.read_text(encoding="utf-8") == canonical_before
    assert not list(tmp_path.glob("*.conflict.*"))
    assert exc.value.details == {"expected": "deadbeef" * 8, "actual": version_of_file(path)}


def test_force_bypasses_precondition_no_conflict_file(tmp_path: Path) -> None:
    path = tmp_path / "e.md"
    frontmatter_io.write(path, _doc({"id": "1", "status": "open"}))

    def merge(cur: Document) -> Document:
        return Document(frontmatter={**cur.frontmatter, "status": "forced"}, body=cur.body)

    write_with_precondition(path, merge=merge, if_version="stale" * 12, force=True)
    assert frontmatter_io.read(path).frontmatter["status"] == "forced"
    # No conflict file produced.
    assert not list(tmp_path.glob("*.conflict.*"))
