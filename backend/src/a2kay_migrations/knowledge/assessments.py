from __future__ import annotations

import re
from typing import TYPE_CHECKING

from atomic_io import atomic_write_text

from a2kay_migrations.kind_rename import listed, notes, read

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_ASSESSMENT = re.compile(r"^type:[ \t]*['\"]?assessment['\"]?[ \t]*$", re.MULTILINE)
_FIELD = re.compile(r"^confidence:[^\n]*\n?", re.MULTILINE)


def migrate_assessments(layout: VaultLayout, say: Callable[[str], None]) -> None:
    moved: list[Path] = []
    for path in notes(layout.vault_root):
        text = read(path)
        if text is None or (front := _FRONT.match(text)) is None or _ASSESSMENT.search(front.group(2)) is None:
            continue
        head, changed = _FIELD.subn("", front.group(2))
        if changed:
            atomic_write_text(path, front.group(1) + head.rstrip("\n") + text[front.end(2) :])
            moved.append(path)
    if moved:
        say(
            f"confidence was dropped from {len(moved)} assessment(s), status and the evidence say how sure we are: "
            f"{listed(layout.vault_root, moved)}"
        )
