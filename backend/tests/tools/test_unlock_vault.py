from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from types import ModuleType


@pytest.fixture
def unlock() -> ModuleType:
    tool = Path(__file__).resolve().parents[3] / "tools" / "unlock_vault.py"
    spec = importlib.util.spec_from_file_location("unlock_vault", tool)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(root: Path, *args: str, ok: bool = True) -> str:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if ok:
        assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.fixture
def style() -> str:
    return "merge"


def record(title: str, tags: str, notes: str, log: str) -> str:
    return f"---\ntitle: {title}\ntags: [{tags}]\nstatus: open\n---\nIntro\n## Notes\n{notes}\n## Log\n{log}\n"


@pytest.fixture
def versions() -> tuple[str | None, str, str]:
    published = (
        "---\ntitle: Published\ntags: [shared, remote]\ncreated: 2026-01-01\nupdated: 2026-03-01\n"
        "---\nPreamble\n## Shared\nPublished words\n## Remote\nRemote only\n"
    )
    local = (
        "---\ntitle: Local\ntags: [shared, local]\ncreated: 2026-02-01\nupdated: 2026-02-01\n"
        "---\nPreamble\n## Shared\nLocal words\n## Local\nLocal only\n"
    )
    return None, local, published


@pytest.fixture
def vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, style: str, versions: tuple[str | None, str, str]) -> Path:
    for key in tuple(os.environ):
        if key.startswith(("GIT_", "A2KAY_")):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Robin Vale")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "robin@example.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Robin Vale")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "robin@example.invalid")
    monkeypatch.setenv("HOME", str(tmp_path))
    remote = tmp_path / "remote.git"
    remote.mkdir()
    git(remote, "init", "--bare", "--initial-branch=main")
    local = tmp_path / "vault"
    git(tmp_path, "clone", str(remote), str(local))
    (local / "unrelated.txt").write_text("original\n")
    base, ours, theirs = versions
    if base is not None:
        (local / "record.md").write_text(base)
    git(local, "add", ".")
    git(local, "commit", "-m", "seed")
    git(local, "push", "-u", "origin", "main")
    published = tmp_path / "published"
    git(tmp_path, "clone", str(remote), str(published))
    (published / "record.md").write_text(theirs)
    git(published, "add", ".")
    git(published, "commit", "-m", "published record")
    git(published, "push")
    (local / "record.md").write_text(ours)
    for index in range(8):
        (local / "waiting.txt").write_text(str(index))
        git(local, "add", ".")
        git(local, "commit", "-m", "waiting")
    git(local, "fetch")
    git(local, "config", "merge.conflictStyle", style)
    git(local, "merge", "origin/main", ok=False)
    assert (local / ".git" / "MERGE_HEAD").exists()
    (local / "unrelated.txt").write_text("uncommitted\n")
    (local / "untracked.txt").write_text("untracked\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "a2kay"
    stub.write_text(
        f"#!{sys.executable}\n"
        "import os, subprocess, pathlib, sys\n"
        "assert sys.argv[1:] == ['sync']\n"
        "assert pathlib.Path.cwd() == pathlib.Path(os.environ['A2KAY_VAULT'])\n"
        "if pathlib.Path('interrupt').exists():\n    sys.exit(3)\n"
        "def git(*args):\n    subprocess.run(['git', *args], check=True, capture_output=True)\n"
        "if pathlib.Path('.git/MERGE_HEAD').exists():\n"
        "    git('add', 'record.md')\n    git('commit', '-m', 'resolved')\n"
        "else:\n    git('push')\n"
        'print(\'{"state": "synced", "private": "DO NOT DISPLAY"}\')\n'
    )
    stub.chmod(0o700)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    return local


@pytest.mark.parametrize("style", ["merge", "diff3", "zdiff3"])
def test_unlocks_and_pushes_without_touching_unrelated_changes(
    unlock: ModuleType, vault: Path, capsys: pytest.CaptureFixture[str], style: str
) -> None:
    assert unlock.main([str(vault), "record.md"]) == 0
    output = capsys.readouterr().out
    assert output.endswith("UNLOCKED AND SYNCED\n")
    assert "DO NOT DISPLAY" not in output
    assert "2 fields/sections" in output
    assert not (vault / ".git" / "MERGE_HEAD").exists()
    assert git(vault, "rev-list", "--count", "@{upstream}..HEAD") == "0"
    assert (vault / "unrelated.txt").read_text() == "uncommitted\n"
    assert (vault / "untracked.txt").read_text() == "untracked\n"
    result = (vault / "record.md").read_text()
    assert "Published words" in result
    assert "Local only" in result
    assert "Remote only" in result
    assert "title: Published" in result
    backups = list(vault.parent.glob("a2kay-conflict-backup-*"))
    assert len(backups) == 1
    assert backups[0].stat().st_mode & 0o777 == 0o700
    assert {p.name for p in backups[0].iterdir()} == {"HEAD.md", "MERGE_HEAD.md", "working.md"}


@pytest.mark.parametrize("reason", ["hand_edit", "second_conflict", "missing_cli", "wrong_stage"])
def test_refuses_before_any_write(
    unlock: ModuleType, vault: Path, monkeypatch: pytest.MonkeyPatch, reason: str, capsys: pytest.CaptureFixture[str]
) -> None:
    if reason == "hand_edit":
        with (vault / "record.md").open("a") as stream:
            stream.write("hand edited\n")
    elif reason == "second_conflict":
        stages = git(vault, "ls-files", "-u").replace("record.md", "second.md") + "\n"
        subprocess.run(["git", "-C", str(vault), "update-index", "--index-info"], input=stages, text=True, check=True)
    elif reason == "missing_cli":
        (vault.parent / "bin" / "a2kay").unlink()

        def missing(_name: str) -> None:
            return None

        monkeypatch.setattr(unlock.shutil, "which", missing)
    else:
        (vault / "other.txt").write_text("other")
        oid = git(vault, "hash-object", "-w", "other.txt")
        subprocess.run(
            ["git", "-C", str(vault), "update-index", "--index-info"], input=f"100644 {oid} 2\trecord.md\n", text=True, check=True
        )
    before = (vault / "record.md").read_bytes()
    index = (vault / ".git" / "index").read_bytes()
    assert unlock.main([str(vault), "record.md"]) != 0
    assert (vault / "record.md").read_bytes() == before
    assert (vault / ".git" / "index").read_bytes() == index
    assert not list(vault.parent.glob("a2kay-conflict-backup-*"))
    assert "STILL LOCKED:" in capsys.readouterr().out


def test_resumes_after_interruption_and_after_merge_completion(unlock: ModuleType, vault: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (vault / "interrupt").touch()
    assert unlock.main([str(vault), "record.md"]) != 0
    merged = (vault / "record.md").read_bytes()
    assert b"<<<<<<<" not in merged
    assert "STILL LOCKED:" in capsys.readouterr().out
    (vault / "interrupt").unlink()
    assert unlock.main([str(vault), "record.md"]) == 0
    assert (vault / "record.md").read_bytes() == merged
    assert unlock.main([str(vault), "record.md"]) == 0
    assert capsys.readouterr().out.endswith("UNLOCKED AND SYNCED\n")


@pytest.mark.parametrize(
    ("ours", "theirs", "kept", "fallback"),
    [
        (
            b"---\nlabels: [a, b]\nlocal: true\n---\nIntro\n## Same\nShort\n",
            b"---\nlabels: [b, c]\nremote: true\n---\nIntro\n## Same\nShort plus more\n",
            b"Short plus more",
            None,
        ),
        (b"---\nbad: [\n---\nLonger local text\n", b"---\nx: y\n---\n", b"Longer local text", "HEAD (your Mac)"),
        (b"---\nx: y\n---\n", b"---\nbad: [\n---\nLonger published text\n", b"Longer published text", "MERGE_HEAD (published)"),
    ],
)
def test_combines_records_and_preserves_longer_unparseable_version(
    unlock: ModuleType, ours: bytes, theirs: bytes, kept: bytes, fallback: str | None
) -> None:
    result, count, side = unlock.combine(ours, theirs)
    assert kept in result
    assert count == 0
    assert side == fallback
    if fallback is None:
        fields, _ = unlock.parse_record(result)
        assert fields == {"labels": ["a", "b", "c"], "local": True, "remote": True}


def test_missing_upstream_reports_action_after_unlock(unlock: ModuleType, vault: Path, capsys: pytest.CaptureFixture[str]) -> None:
    git(vault, "branch", "--unset-upstream")
    assert unlock.main([str(vault), "record.md"]) == 1
    assert capsys.readouterr().out.endswith("UNLOCKED, NOT YET SYNCED: configure an upstream, then run a2kay sync\n")
    assert not (vault / ".git" / "MERGE_HEAD").exists()


def test_marker_labels_are_the_only_ignored_text(unlock: ModuleType, vault: Path) -> None:
    path = vault / "record.md"
    path.write_bytes(
        path.read_bytes().replace(b"<<<<<<< HEAD", b"<<<<<<< Local label").replace(b">>>>>>> origin/main", b">>>>>>> Published label")
    )
    assert unlock.main([str(vault), "record.md"]) == 0


@pytest.mark.parametrize("style", ["merge", "diff3", "zdiff3"])
@pytest.mark.parametrize(
    "versions",
    [
        (
            record("Old", "a, b", "old note", "start"),
            record("Mine", "a, b, mine", "old note", "start\nfrom the Mac"),
            record("Old", "a, theirs", "published note", "start\nfrom the server"),
        )
    ],
)
def test_merges_a_file_edited_on_both_sides_against_its_base(
    unlock: ModuleType, vault: Path, capsys: pytest.CaptureFixture[str], style: str
) -> None:
    assert unlock.main([str(vault), "record.md"]) == 0
    output = capsys.readouterr().out
    assert output.endswith("UNLOCKED AND SYNCED\n")
    assert "0 fields/sections" in output
    result = (vault / "record.md").read_text()
    fields, body = unlock.parse_record(result.encode())
    assert fields == {"title": "Mine", "tags": ["a", "mine", "theirs"], "status": "open"}
    assert body == "Intro\n## Notes\npublished note\n## Log\nstart\nfrom the server\nfrom the Mac\n"
    backup = next(vault.parent.glob("a2kay-conflict-backup-*"))
    assert {p.name for p in backup.iterdir()} == {"BASE.md", "HEAD.md", "MERGE_HEAD.md", "working.md"}


@pytest.mark.parametrize(
    "versions", [(record("Old", "a", "old", "start"), record("Mine", "a", "mine", "start"), record("Theirs", "a", "theirs", "start"))]
)
def test_published_wins_where_both_sides_rewrote_the_same_text(unlock: ModuleType, vault: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert unlock.main([str(vault), "record.md"]) == 0
    assert "2 fields/sections" in capsys.readouterr().out
    result = (vault / "record.md").read_text()
    assert "title: Theirs" in result
    assert "## Notes\ntheirs\n" in result


def test_keeps_both_sections_added_under_the_same_heading(unlock: ModuleType) -> None:
    base = b"---\nx: y\n---\nIntro\n"
    result, count, _ = unlock.combine(base + b"## Turn\nfrom the Mac\n", base + b"## Turn\nfrom the server\n", base)
    assert count == 0
    assert b"from the server\n\n## Turn\nfrom the Mac\n" in result


def test_help_changes_nothing(unlock: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exited:
        unlock.main(["--help"])
    assert exited.value.code == 0
    assert "usage:" in capsys.readouterr().out


def test_dates_compare_instants_across_time_zones(unlock: ModuleType) -> None:
    ours = b"---\ncreated: '2026-01-01T01:00:00+02:00'\nupdated: '2026-01-01T01:00:00+02:00'\n---\n"
    theirs = b"---\ncreated: '2026-01-01T00:00:00Z'\nupdated: '2026-01-01T00:00:00Z'\n---\n"
    result, _, _ = unlock.combine(ours, theirs)
    fields, _ = unlock.parse_record(result)
    assert fields["created"] == "2026-01-01T01:00:00+02:00"
    assert fields["updated"] == "2026-01-01T00:00:00Z"
