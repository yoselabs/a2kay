"""Only `a2kay init` makes a folder a vault; everything else refuses a folder that is not one
and writes nothing there (init-only-vaults D1-D3, D7)."""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from a2kay.app import build_components, init_vault
from a2kay.cli import migrate
from a2kay.core.typed_errors import NotAVaultError

if TYPE_CHECKING:
    from pathlib import Path


def _tree(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` with its bytes: what "unchanged" is checked against."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _a2kay(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "a2kay", *args, "--instance", "init-only", "--config", str(tmp_path / "config")],
        capture_output=True,
        text=True,
        check=False,
    )


def _plain_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / ".gitignore").write_text("build/\n", encoding="utf-8")
    return folder


def test_a_verb_in_a_plain_folder_refuses_and_writes_nothing(tmp_path: Path) -> None:
    folder = _plain_folder(tmp_path)
    before = _tree(folder)

    done = _a2kay(tmp_path, "admin", "health", "--vault", str(folder))

    assert done.returncode != 0
    assert "not a knowledge base" in done.stderr
    assert "a2kay init" in done.stderr
    assert _tree(folder) == before


def test_help_in_a_plain_folder_writes_nothing(tmp_path: Path) -> None:
    folder = _plain_folder(tmp_path)
    before = _tree(folder)

    _a2kay(tmp_path, "admin", "--help", "--vault", str(folder))

    assert _tree(folder) == before


def test_serve_refuses_a_folder_that_is_not_a_vault(tmp_path: Path) -> None:
    folder = tmp_path / "empty"
    folder.mkdir()

    done = _a2kay(tmp_path, "serve", "--vault", str(folder))

    assert done.returncode != 0
    assert str(folder) in done.stderr
    assert "a2kay init" in done.stderr
    assert list(folder.iterdir()) == []


def test_migrate_refuses_a_folder_that_is_not_a_vault(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = _plain_folder(tmp_path)
    before = _tree(folder)
    manifest = tmp_path / "manifest"
    manifest.mkdir()

    code = migrate.main(["validate", "--manifest", str(manifest), "--vault", str(folder), "--config", str(tmp_path / "config")])

    assert code != 0
    assert "a2kay init" in capsys.readouterr().err
    assert _tree(folder) == before


def test_building_components_on_a_plain_folder_raises_before_touching_it(tmp_path: Path) -> None:
    folder = _plain_folder(tmp_path)
    before = _tree(folder)

    with pytest.raises(NotAVaultError) as refused:
        build_components("init-only", vault_root=folder, config_root=tmp_path / "config")

    assert str(folder) in str(refused.value)
    assert _tree(folder) == before


def test_init_makes_a_vault_and_running_it_again_changes_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "vault"
    folder.mkdir()

    first = _a2kay(tmp_path, "init", "--vault", str(folder))
    after_first = _tree(folder)
    second = _a2kay(tmp_path, "init", "--vault", str(folder))

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    for path in (".a2kay/pack.yml", ".gitignore", ".gitattributes"):
        assert path in after_first
    assert any(p.startswith(".a2kay/ontology/") for p in after_first)
    assert _tree(folder) == after_first
    assert "not a git repository" in first.stdout


def test_init_keeps_the_owners_gitignore_lines(tmp_path: Path) -> None:
    folder = _plain_folder(tmp_path)

    init_vault("init-only", vault_root=folder, config_root=tmp_path / "config")

    text = (folder / ".gitignore").read_text(encoding="utf-8")
    assert "build/" in text
    assert ".*.tmp" in text


def test_init_with_a_pack_installs_that_pack(tmp_path: Path) -> None:
    folder = tmp_path / "vault"
    folder.mkdir()

    done = _a2kay(tmp_path, "init", "--pack", "none", "--vault", str(folder))

    assert done.returncode == 0, done.stderr
    # `none` installs no pack kinds; core kinds (`profile`, ADR 0037) come with every vault.
    installed = {p.name for p in (folder / ".a2kay" / "ontology").glob("*.yml")}
    assert "profile.yml" in installed
    assert not installed & {"note.yml", "person.yml", "project.yml"}


def test_a_cloned_vault_opens_without_init(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    origin.mkdir()
    init_vault("init-only", vault_root=origin, config_root=tmp_path / "config-a")
    subprocess.run(["git", "-C", str(origin), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(origin), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(origin), "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "vault"], check=True)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True)

    c = build_components("init-only", vault_root=clone, config_root=tmp_path / "config-b")

    assert "project" in c.ontology.names()


def test_opening_a_vault_writes_nothing_into_it(tmp_path: Path) -> None:
    folder = tmp_path / "vault"
    folder.mkdir()
    init_vault("init-only", vault_root=folder, config_root=tmp_path / "config")
    gitignore = folder / ".gitignore"
    gitignore.write_text(gitignore.read_text(encoding="utf-8").replace(".*.tmp\n", ""), encoding="utf-8")
    before = _tree(folder)

    done = _a2kay(tmp_path, "admin", "health", "--vault", str(folder))

    assert done.returncode == 0, done.stderr
    assert _tree(folder) == before
