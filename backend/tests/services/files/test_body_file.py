"""A body read from a local file: what it returns, and every file it refuses before the write (a2kay-6x01.1)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError, SecretFileNameError
from a2kay.services.files import body_file
from a2kay.services.files.attachments import ATTACH_DIRS_ENV
from a2kay.services.files.body_file import read_body_file
from tests._helpers import as_list

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "desk"
    folder.mkdir()
    (tmp_path / "vault").mkdir()
    monkeypatch.setenv(ATTACH_DIRS_ENV, str(folder))
    return folder


@pytest.mark.parametrize(
    ("content", "strip", "body"),
    [
        pytest.param("## Scope\nCranes.\n", False, "## Scope\nCranes.\n", id="plain_text_is_the_body"),
        pytest.param("---\nrecorder: app\n---\n## Scope\n", False, "---\nrecorder: app\n---\n## Scope\n", id="front_matter_kept"),
        pytest.param("---\nrecorder: app\n---\n## Scope\n", True, "## Scope\n", id="front_matter_stripped"),
        pytest.param("## Scope\n", True, "## Scope\n", id="strip_without_front_matter_is_a_no_op"),
        pytest.param("Grüße aus dem Hafen.\n", False, "Grüße aus dem Hafen.\n", id="utf8_kept"),
    ],
)
def test_a_text_file_is_read_as_the_body(desk: Path, tmp_path: Path, content: str, strip: bool, body: str) -> None:
    (desk / "brief.md").write_text(content, encoding="utf-8")
    assert read_body_file(str(desk / "brief.md"), tmp_path / "vault", strip_front_matter=strip) == body


@pytest.mark.parametrize(
    ("name", "data", "reason"),
    [
        pytest.param("survey.bin", b"\x00\x01binary", "not_text", id="binary"),
        pytest.param("latin.txt", "Café".encode("latin-1"), "not_text", id="not_utf8"),
        pytest.param("bad.md", b"---\n: : bad\n  - x\n---\nbody\n", "front_matter", id="front_matter_that_does_not_parse"),
    ],
)
def test_a_file_that_is_no_body_is_refused(desk: Path, tmp_path: Path, name: str, data: bytes, reason: str) -> None:
    (desk / name).write_bytes(data)
    with pytest.raises(InvalidArgumentError) as err:
        read_body_file(str(desk / name), tmp_path / "vault", strip_front_matter=True)
    assert err.value.details["reason"] == reason
    assert err.value.details["argument"] == "body_file.local_file"


def test_a_file_over_the_cap_is_refused_before_it_is_read(desk: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(body_file, "BODY_FILE_LIMIT", 8)
    (desk / "long.md").write_text("more than eight bytes\n", encoding="utf-8")
    with pytest.raises(InvalidArgumentError) as err:
        read_body_file(str(desk / "long.md"), tmp_path / "vault")
    assert err.value.details["reason"] == "too_large"
    assert "attach" in (err.value.hint or "")


def test_a_path_outside_the_folders_is_refused(desk: Path, tmp_path: Path) -> None:
    outside = tmp_path / "ssh-config.txt"
    outside.write_text("Host *\n", encoding="utf-8")
    with pytest.raises(InvalidArgumentError) as err:
        read_body_file(str(outside), tmp_path / "vault")
    assert "attachment_path_not_allowed" in str(err.value)
    assert err.value.details["argument"] == "body_file.local_file"
    assert str(desk) in as_list(err.value.details["allowed"])


def test_a_folder_is_refused(desk: Path, tmp_path: Path) -> None:
    (desk / "notes").mkdir()
    with pytest.raises(InvalidArgumentError):
        read_body_file(str(desk / "notes"), tmp_path / "vault")


def test_a_secret_files_name_is_refused(desk: Path, tmp_path: Path) -> None:
    (desk / ".env").write_text("SAMPLE_SETTING=placeholder\n", encoding="utf-8")
    with pytest.raises(SecretFileNameError):
        read_body_file(str(desk / ".env"), tmp_path / "vault")
