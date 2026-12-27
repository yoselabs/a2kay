"""Retire ``no_excerpt: translated`` (ADR 0081, vault format 10): a step of ``a2kay migrate``.

A translation is no reason a quote cannot be given: an excerpt carries its own ``lang`` and ``translation`` now, and
``translated`` left the closed set of ``no_excerpt`` reasons (ADR 0072). An entity that still holds it would be refused on
its next write, so the step rewrites that one line in the front matter to ``paraphrased``, the nearest reason left.
Nothing else in a file moves, and a second run finds nothing to do.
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
_RETIRED = re.compile(r"^(no_excerpt:[ \t]*)(['\"]?)translated\2[ \t]*$", re.MULTILINE)


def migrate_excerpts(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Rewrite ``no_excerpt: translated`` to ``paraphrased`` in every note, and say how many it moved."""
    moved: list[Path] = []
    for path in notes(layout.vault_root):
        text = read(path)
        if text is None or (front := _FRONT.match(text)) is None:
            continue
        head, changed = _RETIRED.subn(r"\1paraphrased", front.group(2))
        if changed:
            atomic_write_text(path, front.group(1) + head + text[front.end(2) :])
            moved.append(path)
    if moved:
        say(
            f"no_excerpt: translated became paraphrased on {len(moved)} entit(ies), "
            f"a translation now rides on the excerpt itself (lang, translation): {listed(layout.vault_root, moved)}"
        )
