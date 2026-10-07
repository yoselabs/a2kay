"""`attach.local_file` reads only from the vault and the allowed folders (attach-allowlist).

mcp-feedback r3 §5, r5: the server read any file it could, so one prompt-injected call could pull
``~/.ssh/config`` into a synced git vault, where history keeps it after a delete.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.wire.models import Attach
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.fixture
def c(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Components:
    (tmp_path / "drop").mkdir()
    monkeypatch.setenv("A2KAY_ATTACH_DIRS", str(tmp_path / "drop"))
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")


def _capture(c: Components, path: Path) -> Any:
    return run(c.entity_router.create(type_="capture", title="Note", body="x", attach=Attach(local_file=str(path))))


def test_a_file_in_an_allowed_folder_is_attached(c: Components, tmp_path: Path) -> None:
    f = tmp_path / "drop" / "note.txt"
    f.write_text("hello")
    assert _capture(c, f).ref.startswith("capture/")


def test_a_file_outside_the_allowed_folders_is_refused(c: Components, tmp_path: Path) -> None:
    secret = tmp_path / "ssh-config.txt"
    secret.write_text("Host *")
    with pytest.raises(InvalidArgumentError) as err:
        _capture(c, secret)
    assert "attachment_path_not_allowed" in str(err.value)
    assert str(tmp_path / "drop") in str(err.value.details)


def test_a_dotdot_path_out_of_an_allowed_folder_is_refused(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    with pytest.raises(InvalidArgumentError):
        _capture(c, tmp_path / "drop" / ".." / "ssh-config.txt")


def test_a_symlink_in_an_allowed_folder_to_a_file_outside_is_refused(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    link = tmp_path / "drop" / "innocent.txt"
    link.symlink_to(tmp_path / "ssh-config.txt")
    with pytest.raises(InvalidArgumentError):
        _capture(c, link)


# --- a refused attach writes nothing (r6) ----------------------------------------------------


def _captures(c: Components) -> int:
    total: int = run(c.graph_router.query(type_="capture")).total
    return total


def test_a_refused_attach_creates_no_entity(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    before = _captures(c)
    with pytest.raises(InvalidArgumentError):
        _capture(c, tmp_path / "ssh-config.txt")
    assert _captures(c) == before


def test_an_attach_of_a_refused_type_creates_no_entity(c: Components, tmp_path: Path) -> None:
    f = tmp_path / "drop" / "blob.bin"
    f.write_bytes(b"\x00\x01\x02")
    before = _captures(c)
    with pytest.raises(InvalidArgumentError):
        _capture(c, f)
    assert _captures(c) == before


def test_a_refused_attach_on_update_changes_nothing(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    made = run(c.entity_router.create(type_="capture", title="Note", body="x"))
    attach = Attach(local_file=str(tmp_path / "ssh-config.txt"))
    with pytest.raises(InvalidArgumentError):
        run(c.entity_router.update(ref=made.ref, version=made.version, fields={"title": "Renamed"}, attach=attach))
    assert run(c.entity_router.read(ref=made.ref)).title == "Note"


def test_a_symlink_refusal_names_where_it_resolves(c: Components, tmp_path: Path) -> None:
    (tmp_path / "ssh-config.txt").write_text("Host *")
    link = tmp_path / "drop" / "innocent.txt"
    link.symlink_to(tmp_path / "ssh-config.txt")
    with pytest.raises(InvalidArgumentError) as err:
        _capture(c, link)
    assert f"resolves to {(tmp_path / 'ssh-config.txt').resolve()}" in str(err.value)
