"""The excerpt step of ``a2kay migrate`` (``a2kay_migrations/knowledge/excerpts.py``, ADR 0081, vault format 10).

``no_excerpt: translated`` is retired: a translation is carried by the excerpt itself. An entity that still holds
the old reason would be refused on its next write, so the step rewrites it to ``paraphrased``, the nearest reason
left, and says how many it moved.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay_migrations.knowledge.excerpts import migrate_excerpts

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_NOTE = "Observations/2026/10/robin-gauge-3.md"


def _vault(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _put(layout: VaultLayout, rel: str, text: str) -> None:
    path = layout.vault_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(layout: VaultLayout, rel: str) -> str:
    return (layout.vault_root / rel).read_text(encoding="utf-8")


def _run(layout: VaultLayout) -> list[str]:
    said: list[str] = []
    migrate_excerpts(layout, said.append)
    return said


def _note(reason: str | None) -> str:
    extra = f"no_excerpt: {reason}\n" if reason is not None else ""
    return f"---\ntype: observation\nid: robin-gauge-3\n{extra}---\n## Observed\nGauge 3 read 40 cm high.\n"


def test_the_retired_reason_becomes_paraphrased_and_nothing_else_moves(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _note("translated"))
    said = _run(layout)
    assert _read(layout, _NOTE) == _note("paraphrased")
    assert said == [
        (
            "no_excerpt: translated became paraphrased on 1 entit(ies), "
            f"a translation now rides on the excerpt itself (lang, translation): {_NOTE}"
        )
    ]


@pytest.mark.parametrize("reason", ["not_quotable", "paraphrased", "source_unavailable", None])
def test_every_other_reason_and_an_entity_without_one_is_left_alone(tmp_path: Path, reason: str | None) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _note(reason))
    assert _run(layout) == []
    assert _read(layout, _NOTE) == _note(reason)


def test_a_second_run_changes_nothing_and_says_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _note("translated"))
    _run(layout)
    first = _read(layout, _NOTE)
    assert _run(layout) == []
    assert _read(layout, _NOTE) == first
