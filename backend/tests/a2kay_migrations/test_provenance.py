"""The provenance step of ``a2kay migrate`` (``a2kay_migrations/knowledge/provenance.py``, ADR 0065 item 7, vault format 7).

The scenario in ``migrate_an_older_vault.feature`` drives the main path through the CLI. What is left here are the
edges it does not reach: which entity the rule would refuse, and that the file keeps every other byte.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.core.vault.vault_format import PREDATES_PROVENANCE
from a2kay_migrations.knowledge.provenance import migrate_provenance

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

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


# --- derived_from links that are no record (the second format 7 step) ----------------------------------------------


def _observation(layout: VaultLayout, name: str, *, cites: str | None = None) -> None:
    cited = f"derived_from: ['[[{cites}]]']\n" if cites else ""
    _put(layout, f"Observations/2026/10/{name}.md", f"---\ntitle: Gauge reads high\ntype: observation\ndate: 2026-10-09\n{cited}---\nb\n")


def test_a_link_to_an_observation_moves_to_related_and_the_record_that_observation_cites_is_followed_in(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _observation(layout, "gauge-high", cites="conversation/2026-10-06_10-00-00Z")
    old = "---\ntitle: Use oak\n# kept\ntype: decision\nderived_from: ['[[observation/gauge-high|Gauge]]']\nzeta: 1\n---\nBody\n"
    _put(layout, "Projects/harbor/decisions/0001-use-oak.md", old)
    said = _run(layout)
    assert _read(layout, "Projects/harbor/decisions/0001-use-oak.md") == (
        "---\ntitle: Use oak\n# kept\ntype: decision\nderived_from: ['[[conversation/2026-10-06_10-00-00Z]]']\nzeta: 1\n"
        "related: ['[[observation/gauge-high|Gauge]]']\n---\nBody\n"
    )
    assert any("moved 1 derived_from link(s)" in s and "followed 1 record(s)" in s and "1 decision(s)" in s for s in said)


def test_a_link_to_an_observation_that_cites_nothing_moves_and_the_judgement_is_then_stamped(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _observation(layout, "gauge-high")
    _put(
        layout,
        "Projects/harbor/questions/1-which-oak.md",
        "---\ntitle: Which\ntype: question\nderived_from:\n  - observation/gauge-high\n  - project/harbor\n"
        "related: [person/robin]\n---\nb\n",
    )
    _run(layout)
    assert _read(layout, "Projects/harbor/questions/1-which-oak.md") == (
        f"---\ntitle: Which\ntype: question\nrelated: ['person/robin', 'observation/gauge-high', 'project/harbor']\n{_STAMP}\n---\nb\n"
    )


def test_a_record_link_stays_and_evidence_spares_the_stamp(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _observation(layout, "gauge-high", cites="doc/spec")
    keep = (
        "---\ntitle: A\ntype: assessment\nevidence: [observation/gauge-high]\nderived_from: [observation/gauge-high, source/s1]\n---\nb\n"
    )
    _put(layout, "Projects/harbor/a.md", keep)
    _run(layout)
    text = _read(layout, "Projects/harbor/a.md")
    assert "derived_from: ['source/s1', '[[doc/spec]]']" in text
    assert "related: ['observation/gauge-high']" in text
    assert "source_lost" not in text


def test_the_link_step_is_idempotent_and_leaves_a_clean_judgement_alone(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _observation(layout, "gauge-high", cites="doc/spec")
    _put(layout, "Projects/harbor/d.md", "---\ntitle: A\ntype: decision\nderived_from: [observation/gauge-high]\n---\nb\n")
    clean = "---\ntitle: B\ntype: decision\nderived_from: [doc/x]\n---\nb\n"
    _put(layout, "Projects/harbor/c.md", clean)
    _run(layout)
    once = _read(layout, "Projects/harbor/d.md")
    assert _run(layout) == []
    assert _read(layout, "Projects/harbor/d.md") == once
    assert _read(layout, "Projects/harbor/c.md") == clean
