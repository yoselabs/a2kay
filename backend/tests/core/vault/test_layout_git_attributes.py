"""`.gitattributes`: attachment folders go through LFS, text names do not
(attachments-behind-a-blob-store D1; vault-layout "Git bootstrap files ship in the vault")."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from a2kay.core.vault.layout import VaultLayout

if TYPE_CHECKING:
    from pathlib import Path


def _layout(tmp_path: Path) -> VaultLayout:
    vault = tmp_path / "vault"
    vault.mkdir(exist_ok=True)
    return VaultLayout.resolve("attrs", vault, tmp_path / "config")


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


def test_attributes_current_tells_a_stale_file(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    assert layout.attributes_current() is False  # no file yet

    layout.gitattributes_path.write_text("*.psd binary\n", encoding="utf-8")
    assert layout.attributes_current() is False

    layout.ensure_git_files()
    assert layout.attributes_current() is True
