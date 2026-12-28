"""The kernel-kind rename step of ``a2kay migrate`` (``a2kay_migrations/ontology/kernel_kinds.py``, ADR 0053)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.bootstrap.install import kind_digest
from a2kay_migrations.migrate import migrate_vault
from a2kay_migrations.ontology.kernel_kinds import KERNEL_KIND_RENAMES, rename_kernel_kinds

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

#: An entity of each old kind, where its old pattern put it, and where the new pattern puts it.
_OLD_NOTES = [
    ("signal", "Projects/harbor/signals/gauge-3-drifted.md", "Projects/harbor/observations/gauge-3-drifted.md"),
    ("claim", "Claims/7-gauges-drift-in-winter.md", "Assessments/7-gauges-drift-in-winter.md"),
    ("claim", "Projects/harbor/claims/8-cranes-idle.md", "Projects/harbor/assessments/8-cranes-idle.md"),
    ("probe", "Projects/harbor/probes/3-recalibrate.md", "Projects/harbor/experiments/3-recalibrate.md"),
    ("artifact", "Projects/harbor/artifacts/brief.md", "Projects/harbor/docs/brief.md"),
    ("artifact", "Docs/handbook.md", "Docs/handbook.md"),
    ("capture", "Inbox/4-call-the-harbor-master.md", "Inbox/4-call-the-harbor-master.md"),
    ("company", "Companies/acme/README.md", "Orgs/acme/README.md"),
]


def _vault(tmp_path: Path) -> VaultLayout:
    """A kernel vault as format 1 left it: the old kind files (unedited, the ledger says so) and notes in the old folders."""
    layout = init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    ledger: list[str] = []
    for old, new in KERNEL_KIND_RENAMES.items():
        copy = layout.ontology_dir / f"{new}.yml"
        old_copy = layout.ontology_dir / f"{old}.yml"
        old_copy.write_text(copy.read_text(encoding="utf-8").replace(f"name: {new}", f"name: {old}"), encoding="utf-8")
        copy.unlink()
        ledger.append(f"{old}.yml: {kind_digest(old_copy)}")
    layout.shipped_ledger.write_text("\n".join(ledger) + "\n", encoding="utf-8")
    for old, rel, _new in _OLD_NOTES:
        path = layout.vault_root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"---\ntitle: {path.stem}\ntype: {old}\nabout:\n  - signal/gauge-3-drifted\n---\nSee [[claim/7|Gauges drift]].\n",
            encoding="utf-8",
        )
    (layout.vault_root / "Projects/harbor/artifacts/brief.attachments").mkdir()
    (layout.vault_root / "Projects/harbor/artifacts/brief.attachments/brief.pdf").write_bytes(b"%PDF")
    return layout


def _run(layout: VaultLayout) -> list[str]:
    said: list[str] = []
    rename_kernel_kinds(layout, said.append)
    return said


def test_every_old_kind_file_becomes_the_shipped_new_one_when_the_vault_never_edited_it(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    said = _run(layout)
    assert said[0] == f"kernel kinds renamed (ADR 0053): {', '.join(f'{o} -> {n}' for o, n in KERNEL_KIND_RENAMES.items())}"
    for old, new in KERNEL_KIND_RENAMES.items():
        assert not (layout.ontology_dir / f"{old}.yml").exists()
        assert f"name: {new}" in (layout.ontology_dir / f"{new}.yml").read_text(encoding="utf-8")
    assert not any(f"{old}.yml" in layout.shipped_ledger.read_text(encoding="utf-8") for old in KERNEL_KIND_RENAMES)


@pytest.mark.parametrize(("kind", "old", "new"), _OLD_NOTES, ids=[rel for _k, rel, _n in _OLD_NOTES])
def test_each_note_moves_to_the_new_folder_with_its_type_and_links_renamed(tmp_path: Path, kind: str, old: str, new: str) -> None:
    layout = _vault(tmp_path)
    _run(layout)
    if old != new:
        assert not (layout.vault_root / old).exists()
    text = (layout.vault_root / new).read_text(encoding="utf-8")
    assert f"type: {KERNEL_KIND_RENAMES[kind]}\n" in text
    assert "  - observation/gauge-3-drifted\n" in text, "a bare ref in the frontmatter"
    assert "[[assessment/7|Gauges drift]]" in text, "a link anchor in the body, its label kept"


def test_a_folder_moves_with_its_attachments(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    said = _run(layout)
    assert (layout.vault_root / "Projects/harbor/docs/brief.attachments/brief.pdf").read_bytes() == b"%PDF"
    assert any(s.startswith("moved 6 folder(s)") for s in said)


def test_a_second_run_says_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _run(layout)
    assert _run(layout) == []


def test_the_retired_ids_of_an_old_kind_join_the_new_kind(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    ledger = layout.vault_root / ".a2kay" / "retired-ids.json"
    ledger.write_text(json.dumps({"claim": 12, "assessment": 9, "signal": ["a"], "observation": ["b"], "decision": 3}), encoding="utf-8")
    _run(layout)
    assert json.loads(ledger.read_text(encoding="utf-8")) == {"assessment": 12, "decision": 3, "observation": ["a", "b"]}


def test_the_validation_baseline_follows_the_moved_folders(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    layout.validation_baseline.write_text(
        "Companies/acme/README.md: [body_missing]\nPeople/x/README.md: [body_missing]\n", encoding="utf-8"
    )
    _run(layout)
    text = layout.validation_baseline.read_text(encoding="utf-8")
    assert "Orgs/acme/README.md" in text
    assert "Companies" not in text
    assert "People/x/README.md" in text


def test_an_edited_kind_file_is_renamed_and_retargeted_and_the_shipped_step_reports_it(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    signal = layout.ontology_dir / "signal.yml"
    signal.write_text(signal.read_text(encoding="utf-8").replace("true even if the words were wrong", "Never wrong"), encoding="utf-8")
    said: list[str] = []
    migrate_vault(layout, said.append)
    text = (layout.ontology_dir / "observation.yml").read_text(encoding="utf-8")
    assert "Never wrong" in text
    # The observations step (ADR 0055) retargets the edited copy after the rename.
    assert "{parent_path}/observations/{yyyy}/{mm}/{slug}.md" in text
    assert "set[link[person|org]]" in text
    assert any("kept ontology/observation.yml" in s and "when_to_use changed" in s for s in said)


def test_a_vault_holding_both_names_of_a_kind_keeps_both_and_says_so(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    (layout.ontology_dir / "inbox.yml").write_text("name: inbox\nfile_pattern: Inbox/{id}-{slug}.md\nfields: []\n", encoding="utf-8")
    said = _run(layout)
    assert (layout.ontology_dir / "capture.yml").exists()
    assert any("capture.yml is still there beside inbox.yml" in s for s in said)


def test_a_field_named_after_an_old_kind_keeps_its_name(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    call = layout.vault_root / "Calls/2026/10/2026-10-01_09-00-00Z.md"
    call.parent.mkdir(parents=True)
    call.write_text("---\ntitle: Kickoff\ntype: call\ncompanies:\n  - '[[company/acme|Acme]]'\n---\nNotes.\n", encoding="utf-8")
    _run(layout)
    assert "companies:\n  - '[[org/acme|Acme]]'" in call.read_text(encoding="utf-8")
