"""Migration CLI entrypoint: validate + write/dry-run over a real vault."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.app import init_vault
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
