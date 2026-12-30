from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault_placement import infer_shape
from a2kay.services.files.reid import apply_reid, plan_reid

if TYPE_CHECKING:
    from pathlib import Path

_PATTERNS = {
    "project": "Projects/{id:03}-{slug}/README.md",
    "person": "People/{slug}/README.md",
    "note": "Notes/{slug}.md",
    "task": "{parent_path}/tasks/{id}-{slug}.md",
    "decision": "{parent_path}/decisions/{id:04}-{slug}.md",
}
_ID_TYPES = {"project": "number", "person": "slug", "note": "slug", "task": "slug", "decision": "number"}
_SCHEMAS = {
    name: EntityType(id=IdSpec(type=_ID_TYPES[name]), name=name, file_pattern=p, shape=infer_shape(p))  # type: ignore[arg-type]
    for name, p in _PATTERNS.items()
}


def _put(vault: Path, rel: str, text: str) -> None:
    path = vault / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(vault: Path, rel: str) -> str:
    return (vault / rel).read_text(encoding="utf-8")


def _reid(vault: Path, pairs: dict[str, str]) -> None:
    apply_reid(vault, plan_reid(vault, _SCHEMAS, pairs), _SCHEMAS)


def _bytes(vault: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in vault.rglob("*") if p.is_file()}


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    _put(tmp_path, "Projects/036-harbor/README.md", "---\ntitle: Harbor\n---\nLed by [[person/robin]]. See [[note/plan]].\n")
    _put(tmp_path, "Projects/036-harbor/tasks/5-dredge.md", "---\ntitle: Dredge\n---\nPart of [[project/36|Harbor]].\n")
    _put(tmp_path, "Projects/036-harbor/decisions/0009-use-ferry.md", "---\ntitle: Use ferry\n---\nFor [[project/036]].\n")
    _put(tmp_path, "Projects/036-harbor/attachments/map.txt", "x")
    _put(tmp_path, "People/robin/README.md", "---\ntitle: Robin Vale\n---\nOwns [[project/36#Scope|project/36]].\n")
    related = "related:\n  - '[[person/robin|Robin]]'\n  - '[[project/36|Harbor]]'\nmentor: person/robin\n"
    note = f"---\ntitle: Plan\n{related}---\nSee [[3]] and [[project/36\\|36]].\n"
    _put(tmp_path, "Notes/plan.md", note)
    _put(tmp_path, "Notes/plan.attachments/a.txt", "x")
    _put(tmp_path, ".a2kay/config.yml", "root: project/36\n")
    return tmp_path


def test_a_container_carries_its_children_and_every_link_form_follows(vault: Path) -> None:
    _reid(vault, {"project/36": "project/37", "person/robin": "person/robin-vale"})
    assert (vault / "Projects/037-harbor/README.md").is_file()
    assert (vault / "Projects/037-harbor/tasks/5-dredge.md").is_file()
    assert (vault / "Projects/037-harbor/attachments/map.txt").is_file()
    assert not (vault / "Projects/036-harbor").exists()
    assert (vault / "People/robin-vale/README.md").is_file()
    assert "Led by [[person/robin-vale]]" in _read(vault, "Projects/037-harbor/README.md")
    assert "[[project/37|Harbor]]" in _read(vault, "Projects/037-harbor/tasks/5-dredge.md")
    assert "For [[project/37]]" in _read(vault, "Projects/037-harbor/decisions/0009-use-ferry.md")
    assert "[[project/37#Scope|project/37]]" in _read(vault, "People/robin-vale/README.md")
    note = _read(vault, "Notes/plan.md")
    assert "'[[person/robin-vale|Robin]]'" in note
    assert "mentor: person/robin-vale" in note
    assert "[[project/37\\|37]]" in note
    assert "root: project/37" in _read(vault, ".a2kay/config.yml")


def test_a_leaf_carries_its_attachments_folder_and_the_name_holds_the_new_id(vault: Path) -> None:
    _reid(vault, {"note/plan": "note/roadmap", "decision/9": "decision/10"})
    assert (vault / "Notes/roadmap.md").is_file()
    assert (vault / "Notes/roadmap.attachments/a.txt").is_file()
    assert not (vault / "Notes/plan.attachments").exists()
    assert (vault / "Projects/036-harbor/decisions/0010-use-ferry.md").is_file()
    assert not (vault / "Projects/036-harbor/decisions/0009-use-ferry.md").exists()


def test_a_child_and_its_container_renamed_together_land_in_the_new_folder(vault: Path) -> None:
    _reid(vault, {"project/36": "project/37", "task/5": "task/6"})
    assert (vault / "Projects/037-harbor/tasks/6-dredge.md").is_file()
    assert not (vault / "Projects/037-harbor/tasks/5-dredge.md").exists()


def test_a_link_whose_label_wraps_a_line_follows(vault: Path) -> None:
    _put(vault, "Notes/wrapped.md", "See [[project/36|the harbor\nproject]] and [[project/36#Scope|project/36\nplan]].\n")
    _reid(vault, {"project/36": "project/37"})
    assert "[[project/37|the harbor\nproject]]" in _read(vault, "Notes/wrapped.md")
    assert "[[project/37#Scope|project/37\nplan]]" in _read(vault, "Notes/wrapped.md")


def test_a_label_naming_the_old_id_inside_more_text_follows_on_whole_tokens_only(vault: Path) -> None:
    _put(vault, "People/sam/README.md", "---\ntitle: Sam\n---\nx\n")
    _put(
        vault,
        "Notes/labels.md",
        "[[person/sam|see sam notes]] [[person/sam|person/sam, again]] [[person/sam|samurai sam-2 xsam]]\n[[project/36|step 36 of 3]]\n",
    )
    _reid(vault, {"person/sam": "person/sam-doe", "project/36": "project/37"})
    assert _read(vault, "Notes/labels.md") == (
        "[[person/sam-doe|see sam-doe notes]] [[person/sam-doe|person/sam-doe, again]] [[person/sam-doe|samurai sam-2 xsam]]\n"
        "[[project/37|step 36 of 3]]\n"
    )


def test_a_link_or_address_written_as_a_code_example_is_left_alone(vault: Path) -> None:
    body = "Real [[project/36]] and kay://entity/project/36.\n\n`[[project/36]] kay://entity/project/36`\n\n```\n[[project/36|x]]\nkay://entity/project/36\n```\n"
    _put(vault, "Notes/docs.md", body)
    _reid(vault, {"project/36": "project/37"})
    out = _read(vault, "Notes/docs.md")
    assert out.startswith("Real [[project/37]] and kay://entity/project/37.")
    assert out.endswith(body.split("\n\n", 1)[1])


def test_the_old_id_is_retired_the_way_a_delete_retires_it(vault: Path) -> None:
    _put(vault, ".a2kay/retired-ids.json", json.dumps({"person": ["sam"], "project": 20}))
    _reid(vault, {"project/36": "project/37", "person/robin": "person/robin-vale"})
    assert json.loads(_read(vault, ".a2kay/retired-ids.json")) == {"person": ["robin", "sam"], "project": 36}


def test_a_bare_link_to_the_old_id_is_kept_and_the_id_becomes_an_alias(vault: Path) -> None:
    _put(vault, "People/sam/README.md", "---\ntitle: Sam\n---\nx\n")
    _put(vault, "Notes/other.md", "Ask [[sam]].\n")
    _reid(vault, {"person/sam": "person/sam-doe", "person/robin": "person/robin-vale"})
    assert "[[sam]]" in _read(vault, "Notes/other.md")
    assert "- sam" in _read(vault, "People/sam-doe/README.md")
    assert "aliases" not in _read(vault, "People/robin-vale/README.md")


def test_a_second_run_of_the_same_map_changes_nothing(vault: Path) -> None:
    pairs = {"project/36": "project/37", "person/robin": "person/robin-vale"}
    _reid(vault, pairs)
    before = _bytes(vault)
    plan = plan_reid(vault, _SCHEMAS, pairs)
    assert not plan.changes_anything
    assert len(plan.done) == 2
    _reid(vault, pairs)
    assert _bytes(vault) == before


@pytest.mark.parametrize(
    ("pair", "reason"),
    [
        pytest.param({"person/robin": "person/ro bin"}, "id grammar", id="breaks_the_id_grammar"),
        pytest.param({"person/robin": "note/robin"}, "keeps the kind", id="changes_the_kind"),
        pytest.param({"person/ghost": "person/spirit"}, "no such entity", id="unknown_entity"),
    ],
)
def test_a_bad_pair_is_refused_before_anything_changes(vault: Path, pair: dict[str, str], reason: str) -> None:
    before = _bytes(vault)
    with pytest.raises(InvalidArgumentError, match=reason):
        plan_reid(vault, _SCHEMAS, pair)
    assert _bytes(vault) == before


def test_a_pair_that_names_one_id_twice_changes_nothing(vault: Path) -> None:
    assert not plan_reid(vault, _SCHEMAS, {"project/36": "project/36"}).changes_anything


def test_a_new_id_that_is_live_or_retired_or_taken_twice_is_refused(vault: Path) -> None:
    _put(vault, "Notes/other.md", "---\ntitle: Other\n---\n")
    _put(vault, ".a2kay/retired-ids.json", json.dumps({"note": ["old"]}))
    with pytest.raises(InvalidArgumentError, match="already a live entity"):
        plan_reid(vault, _SCHEMAS, {"note/plan": "note/other"})
    with pytest.raises(InvalidArgumentError, match="retired"):
        plan_reid(vault, _SCHEMAS, {"note/plan": "note/old"})
    with pytest.raises(InvalidArgumentError, match="target of both"):
        plan_reid(vault, _SCHEMAS, {"note/plan": "note/x", "note/other": "note/x"})


def test_a_config_value_the_new_id_would_make_invalid_is_refused(vault: Path) -> None:
    with pytest.raises(InvalidArgumentError, match="settings invalid"):
        plan_reid(vault, _SCHEMAS, {"project/36": "project/Harbor_Two"})


def test_the_plan_names_moves_and_counts_without_writing(vault: Path) -> None:
    plan = plan_reid(vault, _SCHEMAS, {"project/36": "project/37"})
    report = "\n".join(plan.report())
    assert "move Projects/036-harbor -> Projects/037-harbor (folder)" in report
    assert "rewrite Notes/plan.md: 2 reference(s)" in report
    assert (vault / "Projects/036-harbor/README.md").is_file()


def test_attachment_markdown_follows_reid_from_owner_and_other_records(vault: Path) -> None:
    owner = vault / "Projects/036-harbor/README.md"
    owner.write_text(owner.read_text() + "\n![map](<attachments/map.txt>)\n")
    _put(
        vault,
        "Notes/map.md",
        '---\nsummary: "[map](../Projects/036-harbor/attachments/map.txt)"\n'
        "---\n[map](../Projects/036-harbor/attachments/map.txt)\n"
        "```md\n[map](../Projects/036-harbor/attachments/map.txt)\n```\n",
    )
    plan = plan_reid(vault, _SCHEMAS, {"project/36": "project/37"})
    assert "![map](<attachments/map.txt>)" in plan.texts.get("Projects/036-harbor/README.md", owner.read_text())
    rewritten = plan.texts["Notes/map.md"]
    assert rewritten.count("../Projects/037-harbor/attachments/map.txt") == 2
    assert "```md\n[map](../Projects/036-harbor/attachments/map.txt)\n```" in rewritten


def test_leaf_attachment_destinations_follow_reid(vault: Path) -> None:
    _put(vault, "Notes/plan.md", "---\ntitle: Plan\n---\n![file](plan.attachments/a.txt)\n")
    _put(vault, "Notes/link.md", "[file](plan.attachments/a.txt)\n")
    plan = plan_reid(vault, _SCHEMAS, {"note/plan": "note/next"})
    assert "(next.attachments/a.txt)" in plan.texts["Notes/plan.md"]
    assert plan.texts["Notes/link.md"] == "[file](next.attachments/a.txt)\n"
