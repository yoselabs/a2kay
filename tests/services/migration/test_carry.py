"""carry-edits: K edits since the vault took a file in, merged into its entity (carry-k-edits)."""

from __future__ import annotations

import asyncio
import hashlib
import subprocess
from typing import TYPE_CHECKING

from a2kay.app import build_components, init_vault
from a2kay.cli.migrate import main
from a2kay.cli.migration_carry import merge

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

_BASE = "---\ntitle: Notes\n---\n# Notes\n\nOne.\n\nTwo.\n\nThree.\n"


def _setup(tmp_path: Path) -> list[str]:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    k = tmp_path / "k"
    files = {
        "Researches/012-alpha/notes.md": _BASE,
        "Researches/013-beta/notes.md": _BASE,
        "Researches/014-gamma/readme.md": "# Gamma\n",
        "Researches/014-gamma/extra.md": "Extra.\n",
        "Researches/015-delta/rows.md": "Rows.\n",
    }
    for rel, text in files.items():
        (k / rel).parent.mkdir(parents=True, exist_ok=True)
        (k / rel).write_text(text, encoding="utf-8")
    git = ["git", "-C", str(k), "-c", "user.name=S", "-c", "user.email=s@example.com"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "baseline"], check=True)

    c = build_components("default", vault_root=tmp_path / "v", config_root=tmp_path / "c")

    async def made_in_july() -> None:
        def held(source: str) -> dict[str, object]:
            return {"extra": {"k_source": source}}

        alpha_body = "Related: earlier work.\n\n# Notes\n\nOne.\n\nTwo.\n\nThree.\n"
        await c.entity_router.create(
            type_="research", id_="alpha", title="Notes", fields=held("Researches/012-alpha/notes.md"), body=alpha_body
        )
        beta_body = "# Notes\n\nOne.\n\nTwo (as the vault says).\n\nThree.\n"
        await c.entity_router.create(
            type_="research", id_="beta", title="Notes", fields=held("Researches/013-beta/notes.md"), body=beta_body
        )
        # Made from its readme, word for word plus a Related line: the readme's edit merges into it.
        gamma_body = "Related: x.\n\n# Gamma\n"
        await c.entity_router.create(type_="research", id_="gamma", title="Notes", fields=held("Researches/014-gamma"), body=gamma_body)
        await c.entity_router.create(
            type_="research", id_="delta-1", title="Notes", fields=held("Researches/015-delta/rows.md"), body="Row 1.\n"
        )
        await c.entity_router.create(
            type_="research", id_="delta-2", title="Notes", fields=held("Researches/015-delta/rows.md"), body="Row 2.\n"
        )

    asyncio.run(made_in_july())
    c.close()

    (k / "Researches/012-alpha/notes.md").write_text(
        "---\ntitle: Notes, renamed\n---\n> Superseded, kept for the record.\n\n"
        "# Notes\n\nOne.\n\nTwo.\n\nThree.\n\nFour, see [[../099-nowhere/readme.md]].\n",
        encoding="utf-8",
    )
    (k / "Researches/013-beta/notes.md").write_text(_BASE.replace("Two.", "Two (as K says)."), encoding="utf-8")
    (k / "Researches/014-gamma/extra.md").write_text("Extra, edited.\n", encoding="utf-8")
    (k / "Researches/014-gamma/readme.md").write_text("> Note.\n\n# Gamma\n\nMore.\n", encoding="utf-8")
    (k / "Researches/015-delta/rows.md").write_text("Rows, edited.\n", encoding="utf-8")
    argv = ["carry-edits", "--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c"), "--source", str(k)]
    return [*argv, "--baseline", "HEAD", "--report", str(tmp_path / "r.md")]


def _body(tmp_path: Path, slug: str) -> str:
    return (tmp_path / "v" / "Researches" / slug / "README.md").read_text(encoding="utf-8")


def test_a_dry_run_reports_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = _setup(tmp_path)
    before = _body(tmp_path, "alpha")
    assert main(argv) == 0
    assert "would carry 2" in capsys.readouterr().out
    assert _body(tmp_path, "alpha") == before


def test_a_k_edit_is_merged_into_the_vault_body(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = _setup(tmp_path)
    assert main([*argv, "--apply"]) == 0
    assert "carried 2, 1 conflict" in capsys.readouterr().out
    gamma = _body(tmp_path, "gamma")
    assert "More." in gamma
    # The entity names the folder: its stamp says which readme version it holds.
    assert "k_blob:" not in gamma and "k_readme_blob:" in gamma
    alpha = _body(tmp_path, "alpha")
    assert "Related: earlier work." in alpha
    assert "Four, see `[[../099-nowhere/readme.md]]`." in alpha
    # Both sides inserted at the top, nothing of the base between them: the vault's line, then K's.
    assert alpha.index("Related: earlier work.") < alpha.index("> Superseded, kept for the record.") < alpha.index("# Notes")
    assert "k_blob:" in alpha and "source_hash:" in alpha
    # The vault's fields stay; a K frontmatter change is reported, not applied.
    assert "title: Notes\n" in alpha
    report = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "- Researches/012-alpha/notes.md" in report.split("## Fields changed in K")[1].split("##")[0]


def test_an_overlapping_edit_is_a_conflict_and_writes_nothing(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    before = _body(tmp_path, "beta")
    assert main([*argv, "--apply"]) == 0
    assert _body(tmp_path, "beta") == before
    report = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "- Researches/013-beta/notes.md (1)" in report.split("## Conflicts")[1].split("##")[0]


def test_fan_outs_and_unnamed_files_are_listed(tmp_path: Path) -> None:
    argv = _setup(tmp_path)
    assert main(argv) == 0
    report = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "- Researches/015-delta/rows.md" in report.split("## Held by several entities")[1].split("##")[0]
    assert "- Researches/014-gamma/extra.md" in report.split("## Edited, no entity names it")[1].split("##")[0]


def test_a_second_run_carries_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = _setup(tmp_path)
    assert main([*argv, "--apply"]) == 0
    after = {slug: _body(tmp_path, slug) for slug in ("alpha", "gamma")}
    assert after["gamma"].count("> Note.") == 1
    capsys.readouterr()
    assert main([*argv, "--apply"]) == 0
    assert "carried 0" in capsys.readouterr().out
    # What gamma already took is not added twice.
    assert {slug: _body(tmp_path, slug) for slug in ("alpha", "gamma")} == after


def test_merge_keeps_an_insertion_beside_a_region_the_other_side_rewrote() -> None:
    base = "# Title\n\nBody.\n"
    ours = "Related: x.\n\nBody.\n"  # July turned the heading into a Related line
    theirs = "> Banner.\n\n# Title\n\nBody.\n"  # K put a banner above the heading
    assert merge(ours, base, theirs) == ("> Banner.\n\nRelated: x.\n\nBody.\n", 0)
    # The other way round: K rewrote a line, July appended under it.
    assert merge("One.\nTwo.\nAdded.\n", "One.\nTwo.\n", "One.\nTwo, edited.\n") == ("One.\nTwo, edited.\nAdded.\n", 0)


def test_merge_leaves_two_rewrites_of_one_line_a_conflict() -> None:
    _, conflicts = merge("A, vault.\n", "A.\n", "A, K.\n")
    assert conflicts == 1


def test_a_file_written_after_the_baseline_merges_from_the_version_the_writer_took(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _setup(tmp_path)
    k = tmp_path / "k"
    git = ["git", "-C", str(k), "-c", "user.name=S", "-c", "user.email=s@example.com"]
    first = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    argv = [first if a == "HEAD" else a for a in argv]
    written = "# Later\n\nFirst.\n"
    (k / "Researches/016-later").mkdir(parents=True)
    (k / "Researches/016-later/notes.md").write_text(written, encoding="utf-8")
    subprocess.run([*git, "add", "Researches/016-later"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "later"], check=True)
    c = build_components("default", vault_root=tmp_path / "v", config_root=tmp_path / "c")
    extra = {"k_source": "Researches/016-later/notes.md", "source_hash": hashlib.sha256(written.encode()).hexdigest()}
    body = "Related: alpha.\n\n# Later\n\nFirst.\n"
    asyncio.run(c.entity_router.create(type_="research", id_="later", title="Later", fields={"extra": extra}, body=body))
    c.close()
    (k / "Researches/016-later/notes.md").write_text(written + "\nSecond.\n", encoding="utf-8")
    assert main([*argv, "--apply"]) == 0
    later = _body(tmp_path, "later")
    assert "Related: alpha." in later and "Second." in later
    report = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "016-later" not in report.split("## No version to merge from")[1].split("##")[0]


def test_a_base_version_git_does_not_store_appends_what_the_vault_lacks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # A carry from an uncommitted K file stamps a blob git never stored; K moves on again.
    argv = _setup(tmp_path)
    c = build_components("default", vault_root=tmp_path / "v", config_root=tmp_path / "c")

    async def stamp() -> None:
        cur = await c.entity_router.read(ref="research/beta", section="*")
        extra = {**cur.fields["extra"], "k_blob": "0" * 40, "source_hash": "1" * 64}
        await c.entity_router.update(ref="research/beta", version=cur.meta.version, fields={"extra": extra})

    asyncio.run(stamp())
    c.close()
    k = tmp_path / "k" / "Researches/013-beta/notes.md"
    k.write_text(
        k.read_text(encoding="utf-8") + "\n## Later\n\nA section K added after the carry, long enough to count.\n", encoding="utf-8"
    )
    assert main([*argv, "--apply"]) == 0
    beta = _body(tmp_path, "beta")
    assert "Two (as the vault says)." in beta
    assert "A section K added after the carry" in beta
    report = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "- Researches/013-beta/notes.md" in report.split("## Appended: K's version not in git")[1].split("##")[0]
