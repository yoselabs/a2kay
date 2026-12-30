from __future__ import annotations

from typing import Literal

import pytest

from a2kay.core.files import frontmatter_io
from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.services.files.renumber import renumber_collisions

_ASK = EntityType(name="ask", id=IdSpec(type="number"), file_pattern="Asks/{id:03}/README.md", shape="container")
_SCHEMAS = {"ask": _ASK}


def test_two_asks_created_under_one_number_both_exist_with_every_link_reaching_its_own() -> None:
    published = {"Asks/001/README.md": "Published ask\n[[ask/1|Published]]\n", "published.md": "[[ask/1]]\n"}
    late = {"Asks/001/README.md": "Late ask\n[[ask/1|Late]]\n", "late.md": "[[ask/001|Late]]\n"}

    result = renumber_collisions({}, published, late, _SCHEMAS)

    assert result.renames == [("ask/1", "ask/2")]
    merged = {**published, **{path: text for path, text in result.files.items() if text is not None}}
    assert merged["Asks/001/README.md"] == "Published ask\n[[ask/1|Published]]\n"
    assert merged["Asks/002/README.md"] == "Late ask\n[[ask/2|Late]]\n"
    assert merged["published.md"] == "[[ask/1]]\n"
    assert merged["late.md"] == "[[ask/2|Late]]\n"
    assert published["Asks/001/README.md"] == "Published ask\n[[ask/1|Published]]\n"
    assert "Asks/001/README.md" in late


def test_identical_records_and_existing_base_ids_are_not_renumbered() -> None:
    base = {"Asks/001/README.md": "Base\n"}
    published = {"Asks/001/README.md": "Published edit\n", "Asks/002/README.md": "Same\n"}
    late = {"Asks/001/README.md": "Late edit\n", "Asks/002/README.md": "Same\n"}

    result = renumber_collisions(base, published, late, _SCHEMAS)

    assert result.files == late
    assert result.renames == []


def test_base_links_survive_edits_and_new_occurrences_follow_the_late_record() -> None:
    base = {"links.md": "Before [[ask/1|old label]] after\n"}
    published = {**base, "Asks/001/README.md": "Published\n"}
    late = {
        "links.md": "Edited [[ask/1|new label]] after\n",
        "new.md": "New [[ask/1|late]]\n",
        "Asks/001/README.md": "Late\n",
    }

    result = renumber_collisions(base, published, late, _SCHEMAS)

    assert result.files["links.md"] == "Edited [[ask/1|new label]] after\n"
    assert result.files["new.md"] == "New [[ask/2|late]]\n"


def test_all_three_states_reserve_ids_even_when_deleted_on_late_side() -> None:
    base = {"Asks/002/README.md": "Deleted\n"}
    published = {"Asks/001/README.md": "Published\n", "Asks/003/README.md": "Reserved\n"}
    late = {"Asks/001/README.md": "Late\n", "Asks/002/README.md": None, "Asks/004/README.md": "Reserved\n"}

    result = renumber_collisions(base, published, late, _SCHEMAS)

    assert result.renames == [("ask/1", "ask/5")]
    assert result.files["Asks/002/README.md"] is None


def test_container_children_and_binary_attachments_follow_the_record() -> None:
    published = {"Asks/001/README.md": "Published\n"}
    late = {
        "Asks/001/README.md": "---\nid: 1\n---\nLate\n",
        "Asks/001/child.md": "[[ask/1]]\n",
        "Asks/001/attachments/map.bin": b"\x00\xff",
    }

    result = renumber_collisions({}, published, late, _SCHEMAS)

    assert set(result.files) == {"Asks/002/README.md", "Asks/002/child.md", "Asks/002/attachments/map.bin"}
    assert "id: 2" in str(result.files["Asks/002/README.md"])
    assert result.files["Asks/002/child.md"] == "[[ask/2]]\n"
    assert result.files["Asks/002/attachments/map.bin"] == b"\x00\xff"


@pytest.mark.parametrize("id_", ["2026-12-29", "2026-12-29-2", "2026-12-29_12-00-00Z-2"])
def test_dated_collisions_get_a_free_suffix(id_: str) -> None:
    kind: Literal["instant", "date"] = "instant" if "Z" in id_ else "date"
    schema = EntityType(name="ask", id=IdSpec(type=kind), file_pattern="Asks/{id}.md", shape="leaf")
    path = f"Asks/{id_}.md"
    stem = id_.rsplit("-", 1)[0] if id_.endswith("-2") else id_
    expected = f"{stem}-3" if id_.endswith("-2") else f"{stem}-2"

    result = renumber_collisions({}, {path: "Published"}, {path: "Late"}, {"ask": schema})

    assert result.renames == [(f"ask/{id_}", f"ask/{expected}")]
    assert result.files == {f"Asks/{expected}.md": "Late"}


@pytest.mark.parametrize("kind", ["slug", "given"])
def test_non_numbered_ids_are_left_to_the_record_merge(kind: Literal["slug", "given"]) -> None:
    schema = EntityType(name="ask", id=IdSpec(type=kind), file_pattern="Asks/{id}.md", shape="leaf")
    late = {"Asks/harbor.md": "Late"}

    result = renumber_collisions({}, {"Asks/harbor.md": "Published"}, late, {"ask": schema})

    assert result.files == late
    assert result.renames == []


def test_leaf_attachments_and_existing_code_examples_are_preserved() -> None:
    schema = EntityType(name="ask", id=IdSpec(type="number"), file_pattern="Asks/{id:03}.md", shape="leaf")
    late = {
        "Asks/001.md": "---\nparent: ask/1\nuri: kay://entity/ask/1\n---\n[[ask/1#part|Late]]\n`[[ask/1]]`\n",
        "Asks/001.attachments/file.txt": "[[ask/1]]\n",
    }

    result = renumber_collisions({}, {"Asks/001.md": "Published"}, late, {"ask": schema})

    assert result.files["Asks/002.md"] == "---\nparent: ask/2\nuri: kay://entity/ask/2\n---\n[[ask/2#part|Late]]\n`[[ask/1]]`\n"
    assert result.files["Asks/002.attachments/file.txt"] == "[[ask/2]]\n"


def test_new_ambiguous_bare_number_links_are_refused() -> None:
    with pytest.raises(ValueError, match="untyped"):
        renumber_collisions({}, {"Asks/001/README.md": "Published"}, {"Asks/001/README.md": "Late [[1]]"}, _SCHEMAS)


def test_a_destination_folder_with_unidentified_files_is_reserved() -> None:
    result = renumber_collisions(
        {},
        {"Asks/001/README.md": "Published", "Asks/002/attachments/map.bin": b"reserved"},
        {"Asks/001/README.md": "Late"},
        _SCHEMAS,
    )

    assert result.renames == [("ask/1", "ask/3")]


def test_reordered_base_links_keep_their_targets_and_an_inserted_copy_follows_late() -> None:
    published = {"Asks/001/README.md": "Published one", "Asks/002/README.md": "Published two"}
    base = {"links.md": "[[ask/1|First]] [[ask/2|Second]]"}
    late = {
        "Asks/001/README.md": "Late one",
        "Asks/002/README.md": "Late two",
        "links.md": "[[ask/2|Second]] [[ask/1|New]] [[ask/1|First]]",
    }

    result = renumber_collisions(base, published, late, _SCHEMAS)

    assert result.renames == [("ask/1", "ask/3"), ("ask/2", "ask/4")]
    assert result.files["links.md"] == "[[ask/2|Second]] [[ask/3|New]] [[ask/1|First]]"


def test_parent_and_child_collisions_move_once_under_the_new_parent() -> None:
    child = EntityType(name="task", id=IdSpec(type="number"), file_pattern="{parent_path}/tasks/{id:03}.md", shape="leaf")
    schemas = {**_SCHEMAS, "task": child}
    published = {"Asks/001/README.md": "Published", "Asks/001/tasks/001.md": "Published task"}
    late = {"Asks/001/README.md": "Late", "Asks/001/tasks/001.md": "Late [[ask/1]] [[task/1]]"}

    result = renumber_collisions({}, published, late, schemas)

    assert result.renames == [("ask/1", "ask/2"), ("task/1", "task/2")]
    assert result.files == {"Asks/002/README.md": "Late", "Asks/002/tasks/002.md": "Late [[ask/2]] [[task/2]]"}


def test_inline_list_and_structured_link_fields_use_the_schema_codec() -> None:
    schema = EntityType(
        name="ask",
        id=IdSpec(type="number"),
        file_pattern="Asks/{id:03}.md",
        shape="leaf",
        fields=(FieldSpec(name="related", type="list[link[ask]]"),),
    )
    late = {"Asks/001.md": '---\nrelated: [ask/1, {ref: "kay://entity/ask/1", title: Late}]\n---\nLate\n'}

    result = renumber_collisions({}, {"Asks/001.md": "Published"}, late, {"ask": schema})

    doc = frontmatter_io.parse(str(result.files["Asks/002.md"]))
    assert doc.frontmatter["related"] == ["ask/2", "[[ask/2|Late]]"]


@pytest.mark.parametrize(
    ("base_link", "late_links"),
    [
        ("[[ask/1]]", "[[ask/1]] [[ask/1]]"),
        ("[[ask/1|Old]]", "[[ask/1|New]] [[ask/1|Edited]]"),
    ],
)
def test_indistinguishable_base_and_new_occurrences_are_refused(base_link: str, late_links: str) -> None:
    with pytest.raises(ValueError, match="ambiguous provenance"):
        renumber_collisions(
            {"links.md": base_link},
            {"Asks/001/README.md": "Published"},
            {"links.md": late_links, "Asks/001/README.md": "Late"},
            _SCHEMAS,
        )


def test_unchanged_late_files_and_published_links_are_not_rewritten() -> None:
    base = {"links.md": "[[ask/1]]\n"}
    published = {"Asks/001/README.md": "Published [[ask/1]]\n"}
    late = {**base, "Asks/001/README.md": "Late [[ask/1]]\n"}

    result = renumber_collisions(base, published, late, _SCHEMAS)

    assert result.files["links.md"] == base["links.md"]
    assert result.files["Asks/002/README.md"] == "Late [[ask/2]]\n"
    assert published["Asks/001/README.md"] == "Published [[ask/1]]\n"


def test_duplicate_canonical_identities_in_a_snapshot_are_refused() -> None:
    with pytest.raises(ValueError, match="duplicate identity"):
        renumber_collisions({}, {}, {"Asks/001/README.md": "One", "Asks/0001/README.md": "Another"}, _SCHEMAS)


def test_identity_collisions_are_found_across_different_title_paths() -> None:
    schema = EntityType(name="ask", id=IdSpec(type="number"), file_pattern="Asks/{id:03}-{slug}.md", shape="leaf")

    result = renumber_collisions(
        {},
        {"Asks/001-published.md": "Published"},
        {"Asks/001-late.md": "Late [[ask/1]]"},
        {"ask": schema},
    )

    assert result.files == {"Asks/002-late.md": "Late [[ask/2]]"}
    assert result.renames == [("ask/1", "ask/2")]


@pytest.mark.parametrize("destination", ["attachments/a%20b.bin", "<attachments/a b.bin>"])
def test_attachment_destinations_follow_container_and_relative_holders(destination: str) -> None:
    body = f"![receipt]({destination})\n```md\n![literal]({destination})\n```\n"
    target = "<../Asks/001/attachments/a b.bin>" if destination.startswith("<") else "../Asks/001/attachments/a%20b.bin"
    late = {
        "Asks/001/README.md": "Late\n" + body,
        "notes/holder.md": f'---\nsummary: "[receipt]({target})"\n---\n[receipt]({target})\n',
        "Asks/001/attachments/a b.bin": b"late",
    }
    result = renumber_collisions({}, {"Asks/001/README.md": "Published"}, late, _SCHEMAS)
    assert result.files["Asks/002/README.md"] == "Late\n" + body
    assert result.files["notes/holder.md"] == late["notes/holder.md"].replace("Asks/001/", "Asks/002/")
    assert result.files["Asks/002/attachments/a b.bin"] == b"late"


def test_a_base_fenced_example_does_not_claim_a_new_attachment_link() -> None:
    example = "```md\n[file](Asks/001/attachments/a.bin)\n```\n"
    base = {"holder.md": example}
    late = {
        **base,
        "holder.md": example + "[file](Asks/001/attachments/a.bin)\n",
        "Asks/001/README.md": "Late",
    }
    result = renumber_collisions(base, {**base, "Asks/001/README.md": "Published"}, late, _SCHEMAS)
    assert result.files["holder.md"] == example + "[file](Asks/002/attachments/a.bin)\n"
