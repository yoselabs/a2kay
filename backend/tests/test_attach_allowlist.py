"""`attach.local_file` reads only from the vault and the allowed folders (attach-allowlist).

mcp-feedback r3 §5, r5: the server read any file it could, so one prompt-injected call could pull
``~/.ssh/config`` into a synced git vault, where history keeps it after a delete.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.services.files import attachments
from a2kay.wire.models import Attach
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.wire.models import CreateResult


@pytest.fixture
def c(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Components:
    (tmp_path / "drop").mkdir()
    monkeypatch.setenv("A2KAY_ATTACH_DIRS", str(tmp_path / "drop"))
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _inbox(c: Components, path: Path) -> CreateResult:
    return run(c.entity_router.create(type_="inbox", title="Note", body="x", attach=Attach(local_file=str(path))))


def test_a_file_in_an_allowed_folder_is_attached(c: Components, tmp_path: Path) -> None:
    f = tmp_path / "drop" / "note.txt"
    f.write_text("hello")
    assert _inbox(c, f).ref.startswith("inbox/")


def test_a_file_outside_the_allowed_folders_is_refused(c: Components, tmp_path: Path) -> None:
    secret = tmp_path / "ssh-config.txt"
    secret.write_text("Host *")
    with pytest.raises(InvalidArgumentError) as err:
        _inbox(c, secret)
    assert "attachment_path_not_allowed" in str(err.value)
    assert str(tmp_path / "drop") in str(err.value.details)


def test_a_dotdot_path_out_of_an_allowed_folder_is_refused(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    with pytest.raises(InvalidArgumentError):
        _inbox(c, tmp_path / "drop" / ".." / "ssh-config.txt")


def test_a_symlink_in_an_allowed_folder_to_a_file_outside_is_refused(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    link = tmp_path / "drop" / "innocent.txt"
    link.symlink_to(tmp_path / "ssh-config.txt")
    with pytest.raises(InvalidArgumentError):
        _inbox(c, link)


# --- a refused attach writes nothing (r6) ----------------------------------------------------


def _inbox_items(c: Components) -> int:
    total: int = run(c.graph_router.query(type_="inbox")).total
    return total


def test_a_refused_attach_creates_no_entity(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    before = _inbox_items(c)
    with pytest.raises(InvalidArgumentError):
        _inbox(c, tmp_path / "ssh-config.txt")
    assert _inbox_items(c) == before


def test_an_attach_of_a_refused_type_creates_no_entity(c: Components, tmp_path: Path) -> None:
    f = tmp_path / "drop" / "blob.bin"
    f.write_bytes(b"\x00\x01\x02")
    before = _inbox_items(c)
    with pytest.raises(InvalidArgumentError):
        _inbox(c, f)
    assert _inbox_items(c) == before


def test_a_refused_attach_on_update_changes_nothing(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    made = run(c.entity_router.create(type_="inbox", title="Note", body="x"))
    attach = Attach(local_file=str(tmp_path / "ssh-config.txt"))
    with pytest.raises(InvalidArgumentError):
        run(c.entity_router.update(ref=made.ref, version=made.version, fields={"title": "Renamed"}, attach=attach))
    assert run(c.entity_router.read(ref=made.ref)).title == "Note"


def test_a_symlink_refusal_names_where_it_resolves(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    link = tmp_path / "drop" / "innocent.txt"
    link.symlink_to(tmp_path / "ssh-config.txt")
    with pytest.raises(InvalidArgumentError) as err:
        _inbox(c, link)
    assert f"resolves to {(tmp_path / 'ssh-config.txt').resolve()}" in str(err.value)


# --- the default folders: workspaces and downloads, no Drop -----------------------------------


@pytest.fixture
def home_c(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Components:
    """A server with no ``A2KAY_ATTACH_DIRS``: the defaults, against a throwaway home."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("A2KAY_ATTACH_DIRS", raising=False)
    monkeypatch.delenv("A2KAY_INBOX_DIR", raising=False)
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


@pytest.mark.parametrize("folder", ["Workspaces/acme-site", "Downloads"])
def test_a_file_in_a_default_folder_is_attached(home_c: Components, tmp_path: Path, folder: str) -> None:
    f = tmp_path / "home" / folder / "note.txt"
    f.parent.mkdir(parents=True)
    f.write_text("hello")
    assert _inbox(home_c, f).ref.startswith("inbox/")


@pytest.mark.parametrize("folder", ["Documents/Drop", "Documents/elsewhere"])
def test_a_file_outside_the_default_folders_is_refused(home_c: Components, tmp_path: Path, folder: str) -> None:
    f = tmp_path / "home" / folder / "note.txt"
    f.parent.mkdir(parents=True)
    f.write_text("hello")
    with pytest.raises(InvalidArgumentError) as err:
        _inbox(home_c, f)
    assert "attachment_path_not_allowed" in str(err.value)


# --- the agents' scratchpads (a2kay-mfzm) -----------------------------------------------------


def test_a_scratchpad_is_a_root_and_the_refusal_names_it(c: Components, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pad = tmp_path / "claude-1" / "-proj" / "sess" / "scratchpad"
    pad.mkdir(parents=True)
    monkeypatch.setenv("A2KAY_ATTACH_SCRATCH_GLOBS", str(tmp_path / "claude-*" / "*" / "*" / "scratchpad"))
    (pad / "a.txt").write_text("x")
    assert _inbox(c, pad / "a.txt").ref.startswith("inbox/")
    (tmp_path / "claude-1" / "-proj" / "sess" / "other.txt").write_text("x")  # beside the pad, not in it
    with pytest.raises(InvalidArgumentError) as err:
        _inbox(c, tmp_path / "claude-1" / "-proj" / "sess" / "other.txt")
    assert str(pad.resolve()) in str(err.value.details)


def test_the_default_scratch_patterns_are_claude_codes_and_codexs_worktrees_and_not_all_of_tmp_or_codex() -> None:
    expected = (f"/tmp/claude-{os.getuid()}/*/*/scratchpad", "~/.codex/worktrees/*/*")  # noqa: S108
    assert expected == attachments._DEFAULT_SCRATCH_GLOBS
