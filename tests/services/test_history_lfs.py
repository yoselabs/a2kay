"""Attachments are committed; binaries through git LFS, never raw
(attachments-behind-a-blob-store D1, D5-D7; vault-history)."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from typing import TYPE_CHECKING, Any

import git_porcelain as git
import git_porcelain.lfs as porcelain_lfs
import pytest

from a2kay.core.typed_errors import LfsMissingError
from a2kay.services.history import sweep_workspace
from a2kay.services.history_sync import MergeLock, history_sync_for
from a2kay.wire.models import Attach
from tests._helpers import latest
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.services.history_sync import HistorySync

pytestmark = pytest.mark.skipif(not git.lfs_available(), reason="git-lfs is not installed")

PNG = bytes(range(256)) * 40
PDF = b"%PDF-1.7\n" + bytes(range(256)) * 20_000  # ~5 MB, over the sweep's 1 MiB cap
POINTER = b"version https://git-lfs.github.com/spec/v1"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _committed(vault: Path, rel: str, rev: str = "HEAD") -> bytes:
    return subprocess.run(["git", "-C", str(vault), "show", f"{rev}:{rel}"], check=True, capture_output=True).stdout


def run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No global LFS filter: only what a2kay writes into the vault's own config counts."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / ".gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_LFS_SKIP_SMUDGE", raising=False)


def _no_lfs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(porcelain_lfs, "lfs_available", lambda: False)


def _vault(tmp_path: Path, *, remote: bool = False) -> Components:
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    c = init_and_build("lfs", vault_root=vault, config_root=tmp_path / "config", pack="k")
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "bootstrap")
    if remote:
        bare = tmp_path / "remote.git"
        _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
        _git(vault, "remote", "add", "origin", str(bare))
        _git(vault, "push", "-q", "-u", "origin", "main")
    run(c.entity_router.create(type_="project", id_="7", title="Acme"))
    return c


def _drop(tmp_path: Path, name: str, data: bytes) -> str:
    path = tmp_path / "_in" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return str(path)


def _sync(c: Components) -> HistorySync:
    return history_sync_for(c.layout, scope=c.write_scope, history=c.history, reindex=c.admin_router.reconcile)


ATT = "Projects/007-acme/attachments"


def test_a_binary_is_committed_as_a_pointer_and_text_as_content(tmp_path: Path) -> None:
    c = _vault(tmp_path)
    vault = c.layout.vault_root

    run(
        c.entity_router.update(
            ref="project/7", version=latest(c.entity_router, "project/7"), attach=Attach(local_file=_drop(tmp_path, "scan.png", PNG))
        )
    )
    run(
        c.entity_router.update(
            ref="project/7",
            version=latest(c.entity_router, "project/7"),
            attach=Attach(local_file=_drop(tmp_path, "data.json", b'{"a": 1}\n')),
        )
    )

    assert _committed(vault, f"{ATT}/scan.png").startswith(POINTER)
    assert (vault / ATT / "scan.png").read_bytes() == PNG
    assert _committed(vault, f"{ATT}/data.json") == b'{"a": 1}\n'
    assert _git(vault, "status", "--porcelain") == ""


def test_a_moved_entity_keeps_its_binary_in_lfs(tmp_path: Path) -> None:
    c = _vault(tmp_path)
    vault = c.layout.vault_root
    run(c.entity_router.create(type_="project", id_="8", title="Fabrikam"))
    run(c.entity_router.create(type_="artifact", id_="deck", parent="project/7", title="Deck"))
    run(
        c.entity_router.update(
            ref="artifact/deck",
            version=latest(c.entity_router, "artifact/deck"),
            attach=Attach(local_file=_drop(tmp_path, "scan.png", PNG)),
        )
    )
    before = set(_git(vault, "ls-files").splitlines())

    run(c.entity_router.update(ref="artifact/deck", version=latest(c.entity_router, "artifact/deck"), parent="project/8"))

    moved = [p for p in _git(vault, "ls-files").splitlines() if p.endswith("scan.png")]
    assert len(moved) == 1
    assert moved[0] not in before
    assert _committed(vault, moved[0]).startswith(POINTER)


def test_a_hand_dropped_large_pdf_is_swept_as_a_pointer(tmp_path: Path) -> None:
    c = _vault(tmp_path)
    vault = c.layout.vault_root
    (vault / ATT).mkdir(parents=True, exist_ok=True)
    (vault / ATT / "deck.pdf").write_bytes(PDF)

    report = run(sweep_workspace(c.write_scope, c.history, vault=vault))

    assert report.too_large == ()
    assert _committed(vault, f"{ATT}/deck.pdf").startswith(POINTER)


def test_a_pushed_binary_reaches_a_fresh_clone_as_bytes(tmp_path: Path) -> None:
    c = _vault(tmp_path, remote=True)
    run(
        c.entity_router.update(
            ref="project/7", version=latest(c.entity_router, "project/7"), attach=Attach(local_file=_drop(tmp_path, "scan.png", PNG))
        )
    )

    assert _sync(c).push_now().state == "ok"

    clone = tmp_path / "clone"
    _git(tmp_path, "clone", "-q", "--no-checkout", str(tmp_path / "remote.git"), str(clone))
    git.lfs_setup(clone)
    _git(clone, "checkout", "-q", "main")
    assert (clone / ATT / "scan.png").read_bytes() == PNG


def _publish_binary(tmp_path: Path, data: bytes, *, keep_object: bool = True) -> None:
    """Another machine adds `deck.png` to project 7 and pushes it."""
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", "--no-checkout", str(tmp_path / "remote.git"), str(other))
    git.lfs_setup(other)
    _git(other, "checkout", "-q", "main")
    (other / ATT).mkdir(parents=True, exist_ok=True)
    (other / ATT / "deck.png").write_bytes(data)
    _git(other, "add", f"{ATT}/deck.png")
    _git(other, "-c", "user.name=O", "-c", "user.email=o@example.com", "commit", "-qm", "deck")
    git.lfs_push(other, "origin", "main")
    _git(other, "push", "-q", "origin", "main")
    if not keep_object:
        shutil.rmtree(tmp_path / "remote.git" / "lfs" / "objects")


def test_a_binary_from_another_machine_arrives_as_bytes(tmp_path: Path) -> None:
    c = _vault(tmp_path, remote=True)
    assert _sync(c).push_now().state == "ok"
    deck = bytes(reversed(PNG))
    _publish_binary(tmp_path, deck)

    result = run(_sync(c).sync())

    assert result.state == "ok"
    assert (c.layout.vault_root / ATT / "deck.png").read_bytes() == deck


def test_a_missing_lfs_object_skips_the_merge_and_locks_nothing(tmp_path: Path) -> None:
    c = _vault(tmp_path, remote=True)
    assert _sync(c).push_now().state == "ok"
    vault = c.layout.vault_root
    head = _git(vault, "rev-parse", "HEAD")
    _publish_binary(tmp_path, bytes(reversed(PNG)), keep_object=False)

    result = run(_sync(c).sync())

    assert result.state != "ok"
    assert _git(vault, "rev-parse", "HEAD") == head
    assert not (vault / ATT / "deck.png").exists()
    assert _git(vault, "status", "--porcelain") == ""
    assert not MergeLock(vault, c.layout.history_status_path).locked()


def test_a_clone_holding_pointers_gets_bytes_on_its_first_sync(tmp_path: Path) -> None:
    c = _vault(tmp_path, remote=True)
    run(
        c.entity_router.update(
            ref="project/7", version=latest(c.entity_router, "project/7"), attach=Attach(local_file=_drop(tmp_path, "scan.png", PNG))
        )
    )
    assert _sync(c).push_now().state == "ok"
    c.close()
    plain = tmp_path / "plain"
    _git(tmp_path, "clone", "-q", str(tmp_path / "remote.git"), str(plain))  # no filter: pointers
    assert (plain / ATT / "scan.png").read_bytes().startswith(POINTER)
    c2 = init_and_build("lfs-clone", vault_root=plain, config_root=tmp_path / "config2")

    run(_sync(c2).sync())

    assert (plain / ATT / "scan.png").read_bytes() == PNG


def test_without_lfs_a_binary_attach_is_refused_and_nothing_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _vault(tmp_path)
    vault = c.layout.vault_root
    head = _git(vault, "rev-parse", "HEAD")
    _no_lfs(monkeypatch)
    c.history.reset_lfs()

    with pytest.raises(LfsMissingError):
        run(
            c.entity_router.update(
                ref="project/7", version=latest(c.entity_router, "project/7"), attach=Attach(local_file=_drop(tmp_path, "scan.png", PNG))
            )
        )

    assert not (vault / ATT / "scan.png").exists()
    assert _git(vault, "rev-parse", "HEAD") == head
    # A text attachment still goes through: git needs no LFS for it.
    run(
        c.entity_router.update(
            ref="project/7", version=latest(c.entity_router, "project/7"), attach=Attach(local_file=_drop(tmp_path, "data.json", b"{}\n"))
        )
    )
    assert _committed(vault, f"{ATT}/data.json") == b"{}\n"


def test_without_lfs_the_sweep_leaves_a_binary_out_and_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _vault(tmp_path)
    vault = c.layout.vault_root
    _no_lfs(monkeypatch)
    c.history.reset_lfs()
    (vault / ATT).mkdir(parents=True, exist_ok=True)
    (vault / ATT / "scan.png").write_bytes(PNG)
    (vault / "Notes").mkdir(exist_ok=True)
    (vault / "Notes" / "loose.txt").write_text("kept\n", encoding="utf-8")

    run(sweep_workspace(c.write_scope, c.history, vault=vault))

    tracked = _git(vault, "ls-files").splitlines()
    assert f"{ATT}/scan.png" not in tracked
    assert "Notes/loose.txt" in tracked
    health = c.history.health()
    assert health.lfs_missing
    assert f"{ATT}/scan.png" in health.lfs_skipped
    assert "lfs_missing" in _sync(c).push_now().alerts


def test_a_stale_gitattributes_is_reported_not_rewritten(tmp_path: Path) -> None:
    c = _vault(tmp_path)
    attributes = c.layout.gitattributes_path
    attributes.write_text("raw/** binary\n", encoding="utf-8")

    alerts = _sync(c).push_now().alerts

    assert "attributes_stale" in alerts
    assert attributes.read_text(encoding="utf-8") == "raw/** binary\n"
