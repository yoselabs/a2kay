"""The provenance step of ``a2kay migrate`` (``a2kay_migrations/provenance.py``, ADR 0065 item 7, vault format 7).

The scenario in ``migrate_an_older_vault.feature`` drives the main path through the CLI. What is left here are the
edges it does not reach: which entity the rule would refuse, and that the file keeps every other byte.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.core.vault_format import PREDATES_PROVENANCE
from a2kay_migrations.provenance import migrate_provenance

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

_STAMP = f'source_lost: "{PREDATES_PROVENANCE}"'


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
    migrate_provenance(layout, said.append)
    return said


def test_the_reason_is_the_one_the_adr_names() -> None:
    assert PREDATES_PROVENANCE == "predates provenance fields (format 7)"


@pytest.mark.parametrize("kind", ["decision", "question"])
def test_a_decision_or_question_with_no_record_is_stamped_and_keeps_every_other_byte(tmp_path: Path, kind: str) -> None:
    layout = _vault(tmp_path)
    old = f"---\n# kept comment\ntitle: Use oak\ntype: {kind}\nzeta: 1\nalpha: 2\n---\n\nBody  with trailing   \n"
    _put(layout, f"Projects/harbor/{kind}s/use-oak.md", old)
    said = _run(layout)
    assert _read(layout, f"Projects/harbor/{kind}s/use-oak.md") == old.replace("alpha: 2\n---", f"alpha: 2\n{_STAMP}\n---")
    assert any(f"1 {kind}(s)" in s for s in said)


def test_an_entity_that_already_passes_is_untouched(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    cited = "---\ntitle: A\ntype: decision\nderived_from: [conversation/x]\n---\nb\n"
    lost = "---\ntitle: B\ntype: question\nsource_lost: gone\n---\nb\n"
    evidenced = "---\ntitle: C\ntype: assessment\nevidence: ['[[observation/x]]']\n---\nb\n"
    option = "---\ntitle: D\ntype: option\nevidence: [assessment/y]\n---\nb\n"
    for name, text in (("a", cited), ("b", lost), ("c", evidenced), ("d", option)):
        _put(layout, f"Projects/harbor/notes/{name}.md", text)
    assert _run(layout) == []
    assert [_read(layout, f"Projects/harbor/notes/{n}.md") for n in "abcd"] == [cited, lost, evidenced, option]


def test_an_assessment_or_option_with_no_evidence_and_no_record_is_stamped_and_an_empty_list_counts_as_absent(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Projects/harbor/a.md", "---\ntitle: A\ntype: assessment\nevidence: []\ncounter_evidence: [observation/x]\n---\nb\n")
    _put(layout, "Projects/harbor/o.md", "---\ntitle: O\ntype: option\n---\nb\n")
    _run(layout)
    assert _STAMP in _read(layout, "Projects/harbor/a.md")
    assert _STAMP in _read(layout, "Projects/harbor/o.md")


def test_an_observation_with_no_source_is_not_touched(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    old = "---\ntitle: Gauge reads high\ntype: observation\n---\nb\n"
    _put(layout, "Observations/2026/10/gauge.md", old)
    assert _run(layout) == []
    assert _read(layout, "Observations/2026/10/gauge.md") == old


def test_a_second_run_changes_nothing_and_says_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Projects/harbor/d.md", "---\ntitle: A\ntype: decision\n---\nb\n")
    _run(layout)
    once = _read(layout, "Projects/harbor/d.md")
    assert _run(layout) == []
    assert _read(layout, "Projects/harbor/d.md") == once


def test_crlf_files_keep_their_line_endings_and_an_empty_source_lost_key_is_reported_not_doubled(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    path = layout.vault_root / "Projects/harbor/crlf.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"---\r\ntitle: A\r\ntype: decision\r\n---\r\nb\r\n")
    _put(layout, "Projects/harbor/empty.md", "---\ntitle: B\ntype: decision\nsource_lost: ''\n---\nb\n")
    said = _run(layout)
    assert path.read_bytes() == f"---\r\ntitle: A\r\ntype: decision\r\n{_STAMP}\r\n---\r\nb\r\n".encode()
    assert _read(layout, "Projects/harbor/empty.md").count("source_lost") == 1
    assert any("skipped 1" in s for s in said)
