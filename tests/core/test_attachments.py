"""Tests for the path-safety helper (entity-attachments, D-2).

Pure, no-I/O helpers: ``safe_attachment_name`` sanitizes an attachment name to a
bare basename (rejecting empty / ``.`` / ``..`` / separator-bearing names); and
``resolve_within`` resolves a reference and refuses anything escaping the root.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from a2kay.core.attachments import resolve_within, safe_attachment_name
from a2kay.core.typed_errors import ValidationError


def test_safe_attachment_name_accepts_plain_basename() -> None:
    assert safe_attachment_name("estimate.xlsx") == "estimate.xlsx"
    assert safe_attachment_name("mic.wav") == "mic.wav"


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b.txt", "../evil", "sub/dir/x", "foo/", "/abs.txt"])
def test_safe_attachment_name_rejects_traversal_and_separators(bad: str) -> None:
    with pytest.raises(ValidationError) as exc:
        safe_attachment_name(bad)
    assert exc.value.details["reason"] == "invalid_attachment_name"


def test_resolve_within_returns_in_tree_path(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    (root / "sub").mkdir(parents=True)
    resolved = resolve_within(root, "sub/file.txt")
    assert resolved == (root / "sub" / "file.txt").resolve()
    assert resolved.is_relative_to(root.resolve())


def test_resolve_within_rejects_dotdot_escape(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    root.mkdir(parents=True)
    with pytest.raises(ValidationError) as exc:
        resolve_within(root, "../../etc/passwd")
    assert exc.value.details["reason"] == "attachment_out_of_bounds"


def test_resolve_within_rejects_absolute_escape(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    root.mkdir(parents=True)
    with pytest.raises(ValidationError) as exc:
        resolve_within(root, "/etc/passwd")
    assert exc.value.details["reason"] == "attachment_out_of_bounds"


def test_resolve_within_accepts_path_base(tmp_path: Path) -> None:
    root = tmp_path / "vault"
    (root / "attachments").mkdir(parents=True)
    resolved = resolve_within(root, Path("attachments") / "x.pdf")
    assert resolved == (root / "attachments" / "x.pdf").resolve()
