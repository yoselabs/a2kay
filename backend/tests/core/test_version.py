"""a2kay's side of the checked write (ADR 0020): a stale version is ``version_conflict``,
and ``force`` skips the check. The hash and the write are tested in the shelf."""

from __future__ import annotations

from typing import TYPE_CHECKING

import any_frontmatter
import pytest

from a2kay.core.files import frontmatter_io
from a2kay.core.files.document import Document
from a2kay.core.typed_errors import VersionConflictError
from a2kay.core.version import check_precondition, version_of_file, write_with_precondition

if TYPE_CHECKING:
    from pathlib import Path


def _doc(fm: dict, body: str = "body\n") -> Document:
    return Document(frontmatter=dict(fm), body=body)


def test_stale_precondition_is_refused_and_preserves_canonical(tmp_path: Path) -> None:
    path = tmp_path / "e.md"
    frontmatter_io.write(path, _doc({"id": "1", "status": "open"}, body="other-writer-content\n"))
    canonical_before = path.read_text(encoding="utf-8")

    def merge(cur: Document) -> Document:
        return Document(frontmatter={**cur.frontmatter, "status": "mine"}, body="my-content\n")

    with pytest.raises(VersionConflictError) as exc:
        write_with_precondition(path, merge=merge, if_version="deadbeef")

    assert path.read_text(encoding="utf-8") == canonical_before
    assert not list(tmp_path.glob("*.conflict.*"))
    assert exc.value.details == {"expected": "deadbeef", "actual": version_of_file(path)}


def test_force_bypasses_precondition_no_conflict_file(tmp_path: Path) -> None:
    path = tmp_path / "e.md"
    frontmatter_io.write(path, _doc({"id": "1", "status": "open"}))

    def merge(cur: Document) -> Document:
        return Document(frontmatter={**cur.frontmatter, "status": "forced"}, body=cur.body)

    write_with_precondition(path, merge=merge, if_version="stale" * 12, force=True)
    assert frontmatter_io.read(path).frontmatter["status"] == "forced"
    # No conflict file produced.
    assert not list(tmp_path.glob("*.conflict.*"))


def test_a_stale_delete_or_move_is_the_same_conflict(tmp_path: Path) -> None:
    path = tmp_path / "e.md"
    frontmatter_io.write(path, _doc({"id": "1"}))
    check_precondition(path, None)
    check_precondition(path, "stale", force=True)
    with pytest.raises(VersionConflictError) as exc:
        check_precondition(path, "stale")
    assert exc.value.details == {"expected": "stale", "actual": version_of_file(path)}


def test_a_version_is_8_hex_and_a_write_accepts_only_that_short_form(tmp_path: Path) -> None:
    path = tmp_path / "e.md"
    frontmatter_io.write(path, _doc({"id": "1"}))
    short = version_of_file(path)
    assert len(short) == 8
    full = any_frontmatter.version_of_file(path)
    assert full.startswith(short)

    with pytest.raises(VersionConflictError):  # the whole hash is not a version a2kay accepts
        write_with_precondition(path, merge=lambda cur: cur, if_version=full)
    with pytest.raises(VersionConflictError):
        check_precondition(path, full)
    check_precondition(path, short)
    write_with_precondition(path, merge=lambda cur: cur, if_version=short)


def test_a_projection_changes_the_file_but_not_its_version(tmp_path: Path) -> None:
    path = tmp_path / "e.md"
    pending = {"name": "a.pdf", "sha256": "ab", "projection": {"status": "pending"}}
    frontmatter_io.write(path, _doc({"id": "1", "attachments": [pending]}))
    held = version_of_file(path)
    done = {**pending, "projection": {"status": "done", "file": "a.pdf.md"}}
    frontmatter_io.write(path, _doc({"id": "1", "attachments": [done]}))
    assert version_of_file(path) == held
    check_precondition(path, held)  # accepted: the projection is not what the caller wrote
    frontmatter_io.write(path, _doc({"id": "2", "attachments": [done]}))
    assert version_of_file(path) != held
