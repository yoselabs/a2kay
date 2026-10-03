"""fill-bodies: the full K text into the entities July made as summaries (k-full-text)."""

from __future__ import annotations

import asyncio
import subprocess
from typing import TYPE_CHECKING

from a2kay.app import build_components, init_vault
from a2kay.cli.migrate import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

_PROFILE = (
    "---\nkind: person\nname: Robin Vale\ntrust_level: high\n---\n# Robin Vale\n\n"
    "## Role\n\nHead of platform at Acme, owns the payments roadmap since 2025.\n\n"
    "## History\n\nMet at the Fabrikam workshop in Lisbon; introduced Sam Okoro later.\n"
)
_NOTES = "# Notes\n\nThe first finding is that the queue backs up every Monday morning.\n\nThe second is that retries double the load.\n"


def _setup(tmp_path: Path) -> list[str]:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    k = tmp_path / "k"
    for rel, text in {
        "People/901-robin-vale/README.md": _PROFILE,
        "Researches/012-alpha/notes.md": _NOTES,
        "Researches/013-beta/notes.md": _NOTES.replace("queue", "cache"),
    }.items():
        (k / rel).parent.mkdir(parents=True, exist_ok=True)
        (k / rel).write_text(text, encoding="utf-8")
    git = ["git", "-C", str(k), "-c", "user.name=S", "-c", "user.email=s@example.com"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "k"], check=True)

    c = build_components("default", vault_root=tmp_path / "v", config_root=tmp_path / "c")

    async def made_in_july() -> None:
        def held(source: str, title: str) -> dict[str, object]:
            return {"title": title, "extra": {"k_source": source}}

        router = c.entity_router
        robin = held("People/901-robin-vale", "Robin Vale")
        await router.create(type_="person", slug="robin-vale", frontmatter=robin, body="Runs payments at Acme.\n")
        alpha = held("Researches/012-alpha/notes.md", "Alpha")
        await router.create(type_="research", slug="alpha", frontmatter=alpha, body="Queues back up.\n")
        # Made word for word: nothing to fill.
        beta = _NOTES.replace("queue", "cache")
        await router.create(type_="research", slug="beta", frontmatter=held("Researches/013-beta/notes.md", "Beta"), body=beta)

    asyncio.run(made_in_july())
    c.close()
    argv = ["fill-bodies", "--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c")]
    return [*argv, "--source", str(k), "--report", str(tmp_path / "r.md")]


def _file(tmp_path: Path, rel: str) -> str:
    return (tmp_path / "v" / rel).read_text(encoding="utf-8")


def test_a_dry_run_reports_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = _setup(tmp_path)
    before = _file(tmp_path, "People/robin-vale/README.md")
    assert main(argv) == 0
    assert "would fill 2" in capsys.readouterr().out
    assert _file(tmp_path, "People/robin-vale/README.md") == before


def test_a_summary_takes_the_full_text_after_it(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    assert main([*argv, "--apply"]) == 0
    person = _file(tmp_path, "People/robin-vale/README.md")
    assert person.index("Runs payments at Acme.") < person.index("Head of platform at Acme") < person.index("Fabrikam workshop")
    # The entity names the folder: the readme's version is its own stamp; K's fields are kept aside.
    assert "k_readme_blob:" in person and "source_hash:" not in person
    assert "trust_level: high" in person
    alpha = _file(tmp_path, "Researches/alpha/README.md")
    assert "Queues back up." in alpha and "retries double the load" in alpha
    assert "k_blob:" in alpha and "source_hash:" in alpha


def test_a_body_holding_the_text_is_left(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    before = _file(tmp_path, "Researches/beta/README.md")
    assert main([*argv, "--apply"]) == 0
    assert _file(tmp_path, "Researches/beta/README.md") == before


def test_a_second_run_fills_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = _setup(tmp_path)
    assert main([*argv, "--apply"]) == 0
    after = _file(tmp_path, "People/robin-vale/README.md")
    capsys.readouterr()
    assert main([*argv, "--apply"]) == 0
    assert "filled 0" in capsys.readouterr().out
    assert _file(tmp_path, "People/robin-vale/README.md") == after


def test_a_section_the_vault_kept_is_not_written_twice(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    k = tmp_path / "k" / "Researches/012-alpha/notes.md"
    k.write_text(
        "# Notes\n\n## Kept\n\nThe first finding is that the queue backs up every Monday morning.\n\n"
        "## Dropped\n\n### Detail\n\nThe second is that retries double the load on the cluster.\n\n"
        "## Also dropped\n\nA third finding nobody summarised, about the nightly export job.\n",
        encoding="utf-8",
    )
    c = build_components("default", vault_root=tmp_path / "v", config_root=tmp_path / "c")

    async def rewrite() -> None:
        cur = await c.entity_router.read(type_="research", id_="alpha")
        body = "Summary.\n\n## Kept\n\nThe first finding is that the queue backs up every Monday morning.\n"
        await c.entity_router.update(type_="research", id_="alpha", version=cur.version, body=body)

    asyncio.run(rewrite())
    c.close()
    assert main([*argv, "--apply"]) == 0
    alpha = _file(tmp_path, "Researches/alpha/README.md")
    assert alpha.count("queue backs up") == 1
    assert alpha.index("## Dropped") < alpha.index("### Detail") < alpha.index("retries double") < alpha.index("nightly export")
