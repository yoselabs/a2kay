"""`.gitattributes`: attachment folders go through LFS, text names do not
(attachments-behind-a-blob-store D1; vault-layout "Git bootstrap files ship in the vault")."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from a2kay.core.layout import VaultLayout

if TYPE_CHECKING:
    from pathlib import Path

LEGACY = "# a2kay — attachment binaries are opaque; stubs (`*-md/`) diff as text\nraw/** binary\nartifacts/** binary\n"


def _layout(tmp_path: Path) -> VaultLayout:
    vault = tmp_path / "vault"
    vault.mkdir(exist_ok=True)
    return VaultLayout.resolve("attrs", vault, tmp_path / "config")


def _filters(vault: Path, *paths: str) -> dict[str, str]:
    subprocess.run(["git", "-C", str(vault), "init", "-q"], check=True)
    cmd = ["git", "-C", str(vault), "check-attr", "-z", "filter", "--", *paths]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    fields = out.split("\0")
    return {fields[i]: fields[i + 2] for i in range(0, len(fields) - 2, 3)}


def test_attachment_binaries_route_to_lfs_and_text_does_not(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.ensure_git_files()

    filters = _filters(
        layout.vault_root,
        "Notes/lab.attachments/scan.png",
        "Projects/042-x/attachments/deck.PPTX",
        "Notes/lab.attachments/data.CSV",
        "Projects/042-x/attachments/notes.md",
        "Notes/deep/down/genome.attachments/genome.vcf.gz",
        "Notes/lab.md",
        "Notes/picture.png",
    )

    assert filters["Notes/lab.attachments/scan.png"] == "lfs"
    assert filters["Projects/042-x/attachments/deck.PPTX"] == "lfs"
    assert filters["Notes/deep/down/genome.attachments/genome.vcf.gz"] == "lfs"
    assert filters["Notes/lab.attachments/data.CSV"] == "unset"
    assert filters["Projects/042-x/attachments/notes.md"] == "unset"
    assert filters["Notes/lab.md"] == "unspecified"
    assert filters["Notes/picture.png"] == "unspecified"  # outside an attachment folder: not a2kay's


def test_text_attachments_keep_git_default_diff_merge_and_line_endings(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.ensure_git_files()
    subprocess.run(["git", "-C", str(layout.vault_root), "init", "-q"], check=True)

    out = subprocess.run(
        ["git", "-C", str(layout.vault_root), "check-attr", "diff", "merge", "text", "--", "Notes/lab.attachments/data.csv"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout

    assert out.splitlines() == [
        "Notes/lab.attachments/data.csv: diff: unspecified",
        "Notes/lab.attachments/data.csv: merge: unspecified",
        "Notes/lab.attachments/data.csv: text: unspecified",
    ]


def test_the_region_replaces_the_legacy_lines_and_keeps_the_owners(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.gitattributes_path.write_text("*.psd binary\n" + LEGACY, encoding="utf-8")

    assert ".gitattributes" in layout.ensure_git_files()

    text = layout.gitattributes_path.read_text(encoding="utf-8")
    assert text.startswith("*.psd binary\n")
    assert "raw/**" not in text
    assert "artifacts/**" not in text
    assert text.count("# >>> a2kay") == 1


def test_rewriting_an_unchanged_region_leaves_the_file_identical(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    layout.ensure_git_files()
    before = layout.gitattributes_path.read_bytes()

    assert ".gitattributes" not in layout.ensure_git_files()
    assert layout.gitattributes_path.read_bytes() == before


def test_attributes_current_tells_a_stale_file(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    assert layout.attributes_current() is False  # no file yet

    layout.gitattributes_path.write_text(LEGACY, encoding="utf-8")
    assert layout.attributes_current() is False

    layout.ensure_git_files()
    assert layout.attributes_current() is True
