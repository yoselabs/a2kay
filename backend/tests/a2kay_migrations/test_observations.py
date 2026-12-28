"""The observations step of ``a2kay migrate`` (``a2kay_migrations/knowledge/observations.py``, ADR 0055).

The scenario in ``migrate_an_older_vault.feature`` drives the main path through the CLI: a flat
observation moved into its month folder, its nature rewritten and its speaker wrapped. What is left
here are the edges it does not reach.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ruamel.yaml import YAML

from a2kay.app import init_vault
from a2kay_migrations.knowledge.observations import migrate_observations

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout


def _vault(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _put(layout: VaultLayout, rel: str, text: str) -> None:
    path = layout.vault_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _front(layout: VaultLayout, rel: str) -> dict[str, object]:
    front: dict[str, object] = YAML(typ="safe").load((layout.vault_root / rel).read_text(encoding="utf-8").split("---\n")[1])
    return front


def _run(layout: VaultLayout) -> list[str]:
    said: list[str] = []
    migrate_observations(layout, said.append)
    return said


def test_an_observation_with_no_date_falls_back_to_created_and_its_attachments_move_with_it(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(
        layout,
        "Projects/harbor/observations/crane-stalled.md",
        "---\ntitle: Crane stalled\ntype: observation\ncreated: 2026-09-14T08:00:00Z\n---\nIt stalled.\n",
    )
    _put(layout, "Projects/harbor/observations/crane-stalled.attachments/photo.txt", "a photo\n")

    said = _run(layout)

    assert (layout.vault_root / "Projects/harbor/observations/2026/09/crane-stalled.md").is_file()
    assert (layout.vault_root / "Projects/harbor/observations/2026/09/crane-stalled.attachments/photo.txt").is_file()
    assert any("1 moved into month folders" in s for s in said)
    assert any("no source: Projects/harbor/observations/2026/09/crane-stalled.md" in s for s in said)


def test_an_observation_with_nothing_to_date_it_by_is_left_and_named(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Projects/harbor/observations/crane-stalled.md", "---\ntitle: Crane stalled\ntype: observation\n---\nIt stalled.\n")

    said = _run(layout)

    assert (layout.vault_root / "Projects/harbor/observations/crane-stalled.md").is_file()
    assert any("no date to file them by" in s and "crane-stalled.md" in s for s in said)


def test_a_nature_already_a_method_and_a_list_of_speakers_are_left_alone(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    rel = "Projects/harbor/observations/2026/10/crane-stalled.md"
    _put(
        layout,
        rel,
        "---\ntitle: Crane stalled\ntype: observation\ndate: '2026-10-02'\nnature: observed\n"
        "attributed_to:\n  - '[[person/robin|Robin Vale]]'\nderived_from:\n  - '[[source/crane-log|Crane log]]'\n---\nIt stalled.\n",
    )
    before = (layout.vault_root / rel).read_text(encoding="utf-8")

    assert _run(layout) == []
    assert (layout.vault_root / rel).read_text(encoding="utf-8") == before


def test_an_edited_kind_file_gains_the_month_folders_the_methods_and_the_source(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(
        layout,
        ".a2kay/ontology/observation.yml",
        'name: observation\nid: {type: slug}\n# ours\nfile_pattern: "{parent_path}/observations/{slug}.md"\n'
        "when_to_use: Said on a date.\nshape: leaf\nparents: [project]\nfields:\n"
        "  - name: title\n    type: string\n    required: true\n"
        "  - name: nature\n    type: string\n    enum: [experience, assertion, measurement]\n"
        "  - name: attributed_to\n    type: link[person|org]\n",
    )

    said = _run(layout)
    kind = YAML(typ="safe").load((layout.ontology_dir / "observation.yml").read_text(encoding="utf-8"))
    fields = {f["name"]: f for f in kind["fields"]}

    assert kind["file_pattern"] == "{parent_path}/observations/{yyyy}/{mm}/{slug}.md"
    assert kind["root_pattern"] == "Observations/{yyyy}/{mm}/{slug}.md"
    assert fields["nature"]["enum"] == ["said", "observed", "measured", "estimated", "simulated"]
    assert fields["attributed_to"]["type"] == "set[link[person|org]]"
    assert {"derived_from", "source_lost"} <= fields.keys()
    assert kind["exactly_one"][0]["fields"] == ["derived_from", "source_lost"]
    assert {"last_seen", "about_time", "restates"} <= fields.keys()
    assert kind["novelty"] == {"speaker": "attributed_to", "seen": "last_seen"}
    assert "# ours" in (layout.ontology_dir / "observation.yml").read_text(encoding="utf-8")
    assert any("edited by you" in s for s in said)
    assert _run(layout) == []


def test_the_validation_baseline_follows_a_moved_observation(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(
        layout,
        "Projects/harbor/observations/crane-stalled.md",
        "---\ntitle: Crane stalled\ntype: observation\ndate: '2026-10-02'\n---\nIt stalled.\n",
    )
    layout.validation_baseline.write_text("Projects/harbor/observations/crane-stalled.md: [required_field]\n", encoding="utf-8")

    _run(layout)

    assert "Projects/harbor/observations/2026/10/crane-stalled.md" in layout.validation_baseline.read_text(encoding="utf-8")
    assert _front(layout, "Projects/harbor/observations/2026/10/crane-stalled.md")["title"] == "Crane stalled"


def test_a_derived_from_link_to_what_is_no_record_moves_to_related(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    rel = "Projects/harbor/observations/2026/10/crane-stalled.md"
    _put(
        layout,
        rel,
        "---\ntitle: Crane stalled\ntype: observation\ndate: '2026-10-02'\nderived_from:\n"
        "  - '[[research/cranes|Cranes]]'\n  - '[[source/crane-log|Crane log]]'\n---\nIt stalled.\n",
    )

    said = _run(layout)
    front = _front(layout, rel)

    assert front["derived_from"] == ["[[source/crane-log|Crane log]]"]
    assert front["related"] == ["[[research/cranes|Cranes]]"]
    assert any("1 derived_from link(s) named no record" in s for s in said)
    assert _run(layout) == []
