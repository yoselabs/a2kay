"""Migration CLI entrypoint: validate + write/dry-run over a real vault."""

from __future__ import annotations

import asyncio
import subprocess
from typing import TYPE_CHECKING

from a2kay.app import build_components, init_vault
from a2kay.cli.migrate import main
from a2kay.services.migration.manifest import Entry, Manifest, source_hash

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _source(slug: str) -> Entry:
    return Entry(
        source_path=f"Inbox/{slug}.md",
        source_hash=source_hash(slug.encode()),
        target_kind="source",
        id=None,
        frontmatter={"title": slug, "slug": slug},
        clean_body="body",
        relations=[],
        action="create",
    )


def _manifest(tmp_path: Path, *slugs: str) -> Path:
    m = Manifest(tmp_path / "man")
    for s in slugs:
        m.write_entry(_source(s))
    return m.dir


def _argv(cmd: str, man: Path, tmp_path: Path, *extra: str) -> list[str]:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    return [cmd, "--manifest", str(man), "--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c"), *extra]


def _count_sources(tmp_path: Path) -> int:
    d = tmp_path / "v" / "Sources"
    return len(list(d.glob("*.md"))) if d.exists() else 0


def test_validate_ok(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    man = _manifest(tmp_path, "a", "b")
    rc = main(_argv("validate", man, tmp_path))
    assert rc == 0
    assert "manifest OK" in capsys.readouterr().out


def test_validate_rejects_unknown_kind(tmp_path: Path) -> None:
    m = Manifest(tmp_path / "man")
    bad = _source("x")
    bad.target_kind = "dashboard"
    m.write_entry(bad)
    rc = main(_argv("validate", m.dir, tmp_path))
    assert rc == 1


def test_dry_run_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    man = _manifest(tmp_path, "a", "b")
    rc = main(_argv("write", man, tmp_path, "--dry-run"))
    assert rc == 0
    assert _count_sources(tmp_path) == 0
    assert "2 create" in capsys.readouterr().out


def test_write_then_dry_run_is_all_skip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    man = _manifest(tmp_path, "a", "b")
    assert main(_argv("write", man, tmp_path)) == 0
    assert _count_sources(tmp_path) == 2
    capsys.readouterr()
    assert main(_argv("write", man, tmp_path, "--dry-run")) == 0
    assert _count_sources(tmp_path) == 2  # unchanged
    out = capsys.readouterr().out
    assert "0 create" in out and "2 skip" in out


def test_link_sources_dry_run_then_apply(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    c = build_components("default", vault_root=tmp_path / "v", config_root=tmp_path / "c")
    asyncio.run(c.entity_router.create(type_="research", slug="alpha", frontmatter={"title": "Alpha"}))
    c.close()
    (tmp_path / "k" / "Researches" / "012-alpha").mkdir(parents=True)
    (tmp_path / "k" / "Researches" / "012-alpha" / "readme.md").write_text("x", encoding="utf-8")
    argv = ["link-sources", "--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c"), "--source", str(tmp_path / "k")]
    argv += ["--report", str(tmp_path / "r.md")]
    assert main(argv) == 0
    assert "would stamp 1" in capsys.readouterr().out
    assert "Researches/012-alpha" in (tmp_path / "r.md").read_text(encoding="utf-8")
    assert main([*argv, "--apply"]) == 0
    assert "k_source: Researches/012-alpha" in (tmp_path / "v" / "Researches" / "alpha" / "README.md").read_text(encoding="utf-8")


def test_delta_writes_a_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    k = tmp_path / "k"
    (k / "Inbox").mkdir(parents=True)
    (k / "Inbox" / "a.md").write_text("a", encoding="utf-8")
    git = ["git", "-C", str(k)]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-q", "--allow-empty", "-m", "b"], check=True)
    argv = ["delta", "--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c"), "--source", str(k), "--baseline", "HEAD"]
    assert main([*argv, "--report", str(tmp_path / "d.md")]) == 0
    assert "unlinked 1" in capsys.readouterr().out
    assert "- Inbox/a.md" in (tmp_path / "d.md").read_text(encoding="utf-8")


def test_prep_writes_entries_for_unlinked_files_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    k = tmp_path / "k"
    for rel in ("Inbox/a.md", "Inbox/b.md"):
        (k / rel).parent.mkdir(parents=True, exist_ok=True)
        (k / rel).write_text(f"# {rel}\n", encoding="utf-8")
    git = ["git", "-C", str(k)]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-q", "--allow-empty", "-m", "b"], check=True)
    argv = ["prep", "--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c"), "--source", str(k), "--baseline", "HEAD"]
    argv += ["--select", "Inbox/a*", "--manifest", str(tmp_path / "man"), "--report", str(tmp_path / "p.md")]
    assert main(argv) == 0
    assert "1 entries" in capsys.readouterr().out
    assert [e.source_path for e in Manifest(tmp_path / "man").read_entries()] == ["Inbox/a.md"]


def test_prep_typed_writes_entries_and_a_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    folder = tmp_path / "k" / "Projects" / "900-acme"
    (folder / "signals").mkdir(parents=True)
    (folder / "readme.md").write_text("---\nkind: project\nid: 900\nname: Acme\n---\nx\n", encoding="utf-8")
    signal = "---\nkind: signal\nid: S1\nname: A\ndate_observed: 2026-08-01\nfeeds: [H9]\n---\nx\n"
    (folder / "signals" / "S1-a.md").write_text(signal, encoding="utf-8")
    argv = ["prep-typed", "--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c"), "--source", str(tmp_path / "k")]
    argv += ["--folder", "Projects/900-acme", "--corpus", "p160", "--manifest", str(tmp_path / "man"), "--report", str(tmp_path / "r.md")]
    assert main(argv) == 0
    assert "2 entries, 1 dangling" in capsys.readouterr().out
    assert "S1-a.md → H9" in (tmp_path / "r.md").read_text(encoding="utf-8")


def test_prep_edited_takes_edited_files_no_entity_names(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    c = build_components("default", vault_root=tmp_path / "v", config_root=tmp_path / "c")
    held = {"title": "Acme", "extra": {"k_source": "Projects/900-acme"}}
    asyncio.run(c.entity_router.create(type_="research", slug="acme", frontmatter=held))
    c.close()
    k = tmp_path / "k" / "Projects" / "900-acme"
    k.mkdir(parents=True)
    for name in ("README.md", "notes.md", "same.md"):
        (k / name).write_text("before\n", encoding="utf-8")
    git = ["git", "-C", str(tmp_path / "k"), "-c", "user.name=S", "-c", "user.email=s@example.com"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "b"], check=True)
    for name in ("README.md", "notes.md"):
        (k / name).write_text("after\n", encoding="utf-8")
    argv = ["prep", "--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c"), "--source", str(tmp_path / "k"), "--baseline", "HEAD"]
    argv += ["--state", "edited", "--select", "Projects/*", "--manifest", str(tmp_path / "man"), "--report", str(tmp_path / "p.md")]
    assert main(argv) == 0
    entries = Manifest(tmp_path / "man").read_entries()
    assert [(e.source_path, e.parent_source) for e in entries] == [("Projects/900-acme/notes.md", "Projects/900-acme")]
    assert "Projects/900-acme/README.md" in (tmp_path / "p.md").read_text(encoding="utf-8")


def test_prep_covered_takes_unchanged_files_no_entity_names(tmp_path: Path) -> None:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    c = build_components("default", vault_root=tmp_path / "v", config_root=tmp_path / "c")
    held = {"title": "Acme", "extra": {"k_source": "Projects/900-acme"}}
    asyncio.run(c.entity_router.create(type_="research", slug="acme", frontmatter=held))
    c.close()
    k = tmp_path / "k" / "Projects" / "900-acme"
    k.mkdir(parents=True)
    for name in ("README.md", "notes.md"):
        (k / name).write_text("same\n", encoding="utf-8")
    git = ["git", "-C", str(tmp_path / "k"), "-c", "user.name=S", "-c", "user.email=s@example.com"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "b"], check=True)
    argv = ["prep", "--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c"), "--source", str(tmp_path / "k"), "--baseline", "HEAD"]
    argv += ["--state", "covered", "--select", "Projects/*", "--manifest", str(tmp_path / "man"), "--report", str(tmp_path / "p.md")]
    assert main(argv) == 0
    entries = Manifest(tmp_path / "man").read_entries()
    assert [(e.source_path, e.parent_source) for e in entries] == [("Projects/900-acme/notes.md", "Projects/900-acme")]
