"""Drop ``assessment.confidence`` (ADR 0081, vault format 10): a step of ``a2kay migrate``.

How sure we are is read from the assessment's status and the strength of its evidence (ADR 0043 item 4); the field
contradicted that and is gone from the kind. An assessment that still holds it would be refused on its next write,
so the step deletes that one line from the front matter of each assessment. Nothing else in a file moves, and a
second run finds nothing to do.
"""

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
    """Delete ``confidence`` from the front matter of every assessment, and say how many it moved."""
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
