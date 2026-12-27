"""A link field value is a link, not wikilink text (links-as-values).

The agent names a target as ``type/id`` or a name; the write resolves it among the kinds the
field accepts and stores it anchored on ``type/id`` when it binds; a read shows ``{ref, title}``
from the graph. Each test maps to a scenario of the change's specs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.typed_errors import A2KayError, LinkTargetKindError, ValidationFailedError
from tests._helpers import as_map, as_str, maps, run, statements_field
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.wire.models import CreateResult, EntityRead, WriteResult


class World:
    """A vault with orgs, people who work at them, and notes that link anything."""

    def __init__(self, tmp_path: Path) -> None:
        self.c: Components = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg")
        ontology = self.c.ontology
        ontology.upsert(
            EntityType(
                id=IdSpec(type="slug"),
                name="org",
                file_pattern="Orgs/{slug}.md",
                shape="leaf",
                when_to_use="An org.",
                fields=(FieldSpec(name="title", required=True),),
            )
        )
        person = ontology.get("person")
        ontology.upsert(
            person.model_copy(
                update={
                    "fields": (
                        *person.fields,
                        FieldSpec(name="employers", type="list[link[org]]"),
                        FieldSpec(name="manager", type="link[person]"),
                        FieldSpec(name="role"),
                        statements_field(),
                    )
                }
            )
        )
        note = ontology.get("note")
        ontology.upsert(note.model_copy(update={"fields": (*note.fields, FieldSpec(name="see_also", type="link[any]"))}))
        self.vault = self.c.layout.vault_root

    # --- verbs ------------------------------------------------------------

    def create(self, type_: str, id_: str, *, title: str, **fields: object) -> CreateResult:
        return run(self.c.entity_router.create(type_=type_, id_=id_, title=title, fields=fields))

    def note(self, id_: str, body: str = "", **fields: object) -> CreateResult:
        return run(self.c.entity_router.create(type_="note", id_=id_, title=id_, fields=fields, body=body))

    def read(self, type_: str, id_: str) -> EntityRead:
        return run(self.c.entity_router.read(ref=f"{type_}/{id_}"))

    def update(self, type_: str, id_: str, body: str | None = None, title: str | None = None, **fields: object) -> WriteResult:
        version = self.read(type_, id_).meta.version
        return run(self.c.entity_router.update(ref=f"{type_}/{id_}", version=version, title=title, fields=fields, body=body))

    def delete(self, type_: str, id_: str) -> None:
        run(self.c.entity_router.delete(ref=f"{type_}/{id_}", force=True))

    # --- files ------------------------------------------------------------

    def person_file(self, slug: str) -> Path:
        return self.vault / "People" / slug / "README.md"

    def text(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def hand_edit(self, path: Path, old: str, new: str) -> None:
        """The owner edits the file outside a2kay; the watcher's reconcile indexes it."""
        text = self.text(path)
        assert old in text, text
        path.write_text(text.replace(old, new), encoding="utf-8")
        run(self.c.admin_router.reconcile())

    def edges(self, source: str, edge_type: str) -> list[tuple[str, str, str | None]]:
        return sorted((e.key, e.origin, e.target_uri) for e in self.c.graph.outgoing(source) if e.edge_type == edge_type)


@pytest.fixture
def w(tmp_path: Path) -> World:
    return World(tmp_path)


def _acme(w: World) -> None:
    w.create("org", "acme", title="Acme")


def _second_acme(w: World) -> None:
    """A second org titled Acme, written by hand: a write refuses a twin (duplicate_entity), a file need not obey."""
    path = w.vault / "Orgs" / "acme-2.md"
    path.write_text("---\ntype: org\ntitle: Acme\n---\nA second Acme.\n", encoding="utf-8")
    run(w.c.admin_router.reconcile())


# --- id-links: a link field value resolves when it is written -------------------------


def test_a_unique_name_binds_and_is_stored_anchored(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme"])
    assert "[[org/acme|Acme]]" in w.text(w.person_file("robin-vale"))
    assert w.edges("kay://entity/person/robin-vale", "employers") == [("org/acme", "wikilink", "kay://entity/org/acme")]


def test_a_name_shared_by_two_entities_is_refused_with_candidates(w: World) -> None:
    _acme(w)
    _second_acme(w)
    w.create("person", "robin-vale", title="Robin Vale")
    before = w.text(w.person_file("robin-vale"))

    with pytest.raises(A2KayError, match="ambiguous_ref") as caught:
        w.update("person", "robin-vale", employers=["Acme"])

    details = caught.value.details
    assert caught.value.code == "ambiguous_ref"
    assert details["field"] == "employers"
    assert details["text"] == "Acme"
    assert sorted(as_str(c["ref"]) for c in maps(details["candidates"])) == ["org/acme", "org/acme-2"]
    assert all(c["title"] == "Acme" for c in maps(details["candidates"]))
    assert w.text(w.person_file("robin-vale")) == before


def test_a_name_matching_nothing_is_stored_waiting(w: World) -> None:
    # Stored as plain text, a waiting frontmatter reference — never a broken `[[…]]`
    # (write-values-fit-their-field) — and reported in the result.
    made = w.create("person", "robin-vale", title="Robin Vale", employers=["Fabrikam"])
    assert "- Fabrikam\n" in w.text(w.person_file("robin-vale"))
    assert "[[Fabrikam]]" not in w.text(w.person_file("robin-vale"))
    assert w.edges("kay://entity/person/robin-vale", "employers") == [("Fabrikam", "frontmatter_ref", None)]
    assert w.c.graph.broken_refs() == []
    assert [x for x in made.warnings if x.startswith("unbound_link: employers holds 'Fabrikam'")]


def test_a_type_id_binds_across_a_namesake_of_another_kind(w: World) -> None:
    _acme(w)
    w.create("person", "acme", title="Acme")
    w.note("intro", see_also="org/acme")
    assert "[[org/acme|Acme]]" in w.text(w.vault / "Notes" / "intro.md")
    assert w.edges("kay://entity/note/intro", "see_also") == [("org/acme", "wikilink", "kay://entity/org/acme")]


def test_a_slash_in_a_name_is_not_an_address(w: World) -> None:
    w.note("intro", see_also="R&D/Ops")
    assert "see_also: R&D/Ops" in w.text(w.vault / "Notes" / "intro.md")
    assert w.read("note", "intro").fields["see_also"] == {"ref": None, "title": "R&D/Ops"}


@pytest.mark.parametrize(
    "employers",
    ["[[Acme]]", {"ref": "org/acme", "title": "Acme"}],
    ids=["legacy_wikilink_input_is_still_accepted", "read_mapping_input_is_accepted"],
)
def test_an_input_spelling_is_accepted(w: World, employers: object) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=[employers])
    assert "[[org/acme|Acme]]" in w.text(w.person_file("robin-vale"))


def test_a_read_value_round_trips(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme"])
    employers = w.read("person", "robin-vale").fields["employers"]
    assert employers == [{"ref": "org/acme", "title": "Acme"}]
    assert w.update("person", "robin-vale", employers=employers).changed is False


# --- validation: a link points at a kind its field accepts ----------------------------


def test_a_name_matching_only_another_kind_is_refused(w: World) -> None:
    w.note("intro-call")
    with pytest.raises(LinkTargetKindError, match="link_target") as caught:
        w.create("person", "robin-vale", title="Robin Vale", employers=["intro-call"])
    assert caught.value.code == "link_target_kind"
    details = dict(caught.value.details)
    # The refusal names the kind, the call that returns its whole contract, and the field's own spec.
    assert (details.pop("kind"), details.pop("contract")) == ("person", 'intro(kinds=["person"], purpose="write")')
    assert as_map(details.pop("spec"))["type"] == "list[link[org]]"
    assert details == {"field": "employers", "ref": "note/intro-call", "actual_kind": "note", "accepted_kinds": ["org"]}


def test_an_anchor_at_the_wrong_kind_is_refused(w: World) -> None:
    w.create("person", "sam-okoro", title="Sam Okoro")
    with pytest.raises(LinkTargetKindError, match="link_target") as caught:
        w.create("person", "robin-vale", title="Robin Vale", employers=["person/sam-okoro"])
    assert caught.value.details["ref"] == "person/sam-okoro"
    assert caught.value.details["actual_kind"] == "person"


def test_a_name_or_a_ref_naming_nothing_yet_waits_and_binds_when_it_appears(w: World) -> None:
    """a2kay-6x01.11: a forward link in a link field is kept and binds when its target is created."""
    named = w.create("person", "robin-vale", title="Robin Vale", employers=["Fabrikam"])
    assert "- Fabrikam\n" in w.text(w.person_file("robin-vale"))
    assert any(x.startswith("unbound_link: employers") for x in named.warnings)

    anchored = w.create("person", "sam-okoro", title="Sam Okoro", employers=["org/zephyr"])
    assert any("'org/zephyr', which is not created yet" in x for x in anchored.warnings)
    w.create("org", "zephyr", title="Zephyr")
    assert w.read("person", "sam-okoro").fields["employers"] == [{"ref": "org/zephyr", "title": "Zephyr"}]


def test_a_ref_that_can_never_name_an_entity_is_refused(w: World) -> None:
    with pytest.raises(A2KayError, match="link_not_found"):
        w.create("person", "sam-okoro", title="Sam Okoro", employers=["org/Zephyr"])
    assert not w.person_file("sam-okoro").exists()


# --- id-links: a name-only link is anchored only when a2kay writes its entity ----------


def test_an_update_through_a2kay_anchors_a_name_only_link(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme"])
    w.hand_edit(w.person_file("robin-vale"), "[[org/acme|Acme]]", "[[Acme]]")

    w.update("person", "robin-vale", role="CTO")

    text = w.text(w.person_file("robin-vale"))
    assert "[[org/acme|Acme]]" in text
    assert "[[Acme]]" not in text


def test_a_no_op_update_does_not_anchor(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme"], role="CTO")
    w.hand_edit(w.person_file("robin-vale"), "[[org/acme|Acme]]", "[[Acme]]")

    assert w.update("person", "robin-vale", role="CTO").changed is False
    assert "[[Acme]]" in w.text(w.person_file("robin-vale"))


def test_a_hand_edit_is_not_rewritten(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Fabrikam"])
    w.hand_edit(w.person_file("robin-vale"), "- Fabrikam", "- '[[Acme]]'")

    assert "[[Acme]]" in w.text(w.person_file("robin-vale"))
    assert w.edges("kay://entity/person/robin-vale", "employers") == [("Acme", "wikilink", "kay://entity/org/acme")]


def test_a_stored_ambiguous_name_does_not_block_an_unrelated_update(w: World) -> None:
    _acme(w)
    _second_acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Fabrikam"])
    w.hand_edit(w.person_file("robin-vale"), "- Fabrikam", "- '[[Acme]]'")

    assert w.update("person", "robin-vale", role="CTO").changed is True
    assert "[[Acme]]" in w.text(w.person_file("robin-vale"))


# --- id-links: a bound link is stored anchored, survives a rename and a namesake -------


def test_an_anchored_link_survives_a_rename_and_a_namesake(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme"])
    w.update("org", "acme", title="Acme Holdings")
    _second_acme(w)

    assert w.edges("kay://entity/person/robin-vale", "employers") == [("org/acme", "wikilink", "kay://entity/org/acme")]


# --- id-links: a link field is read from every spelling a file holds -------------------


def test_an_old_bare_value_still_reads_as_a_frontmatter_reference(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Fabrikam"])
    w.hand_edit(w.person_file("robin-vale"), "- Fabrikam", "- Acme")

    assert w.edges("kay://entity/person/robin-vale", "employers") == [("Acme", "frontmatter_ref", "kay://entity/org/acme")]
    assert w.read("person", "robin-vale").fields["employers"] == [{"ref": "org/acme", "title": "Acme"}]


def test_an_unquoted_wikilink_in_yaml_still_reads(w: World) -> None:
    w.create("person", "sam-okoro", title="Sam Okoro")
    w.create("person", "robin-vale", title="Robin Vale", manager="Fabrikam")
    w.hand_edit(w.person_file("robin-vale"), "manager: Fabrikam", "manager: [[Sam Okoro]]")

    assert w.edges("kay://entity/person/robin-vale", "manager") == [("Sam Okoro", "wikilink", "kay://entity/person/sam-okoro")]
    assert "manager: [[Sam Okoro]]" in w.text(w.person_file("robin-vale"))


# --- entity-crud: a link field reads as ref and title ---------------------------------


def test_a_bound_link_reads_with_the_targets_current_title(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme"])
    w.update("org", "acme", title="Acme Holdings")

    assert w.read("person", "robin-vale").fields["employers"] == [{"ref": "org/acme", "title": "Acme Holdings"}]


def test_a_waiting_link_reads_with_a_null_ref(w: World) -> None:
    w.create("person", "robin-vale", title="Robin Vale", employers=["Fabrikam"])
    assert w.read("person", "robin-vale").fields["employers"] == [{"ref": None, "title": "Fabrikam"}]


def test_a_forced_delete_removes_the_link_from_the_field(w: World) -> None:
    """Not left as the name "Acme": a name in a link field binds to the next "Acme" (r3 W1)."""
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme"])
    w.delete("org", "acme")

    assert "employers" not in w.read("person", "robin-vale").fields


def test_an_inline_items_link_reads_the_same_way(w: World) -> None:
    w.create("source", "acme-contract", title="Acme contract")
    w.create("person", "robin-vale", title="Robin Vale", statements=[{"content": "works at Acme", "evidence": ["source/acme-contract"]}])

    (statement,) = maps(w.read("person", "robin-vale").fields["statements"])
    assert statement["evidence"] == [{"ref": "source/acme-contract", "title": "Acme contract"}]
    assert "[[source/acme-contract|Acme contract]]" in w.text(w.person_file("robin-vale"))


# --- entity-crud: a write reports unresolved body mentions ----------------------------


def test_a_mention_of_nothing_is_refused(w: World) -> None:
    with pytest.raises(ValidationFailedError) as caught:
        w.note("met", body="Met [[Fabrikam]] today")
    (finding,) = maps(caught.value.details["findings"])
    assert (finding["check"], finding["text"]) == ("link_not_found", "Fabrikam")


def test_an_ambiguous_mention_is_refused_with_its_candidates(w: World) -> None:
    _acme(w)
    _second_acme(w)
    w.note("call")
    with pytest.raises(ValidationFailedError) as caught:
        w.update("note", "call", body="Call with [[Acme]]")

    (finding,) = maps(caught.value.details["findings"])
    assert finding["text"] == "Acme"
    assert sorted(as_str(c["ref"]) for c in maps(finding["candidates"])) == ["org/acme", "org/acme-2"]


def test_a_resolved_mention_is_not_reported(w: World) -> None:
    w.create("person", "robin-vale", title="Robin Vale")
    assert w.note("lunch", body="Lunch with [[Robin Vale]]").unresolved_mentions == []


def test_a_mention_in_a_code_span_is_not_reported(w: World) -> None:
    assert w.note("syntax", body="Write `[[Fabrikam]]` to link.").unresolved_mentions == []


# --- id-links: display-name resync covers link fields ---------------------------------


def _resync(w: World) -> int:
    return run(w.c.admin_router.resync_link_names()).links_updated


def test_resync_updates_a_link_field(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme"])
    w.hand_edit(w.vault / "Orgs" / "acme.md", "title: Acme", "title: Acme Holdings")

    assert _resync(w) == 1
    assert "[[org/acme|Acme Holdings]]" in w.text(w.person_file("robin-vale"))
    assert _resync(w) == 0


def test_resync_updates_an_inline_items_link(w: World) -> None:
    w.create("source", "contract", title="Draft contract")
    w.create("person", "robin-vale", title="Robin Vale", statements=[{"content": "signed", "evidence": ["source/contract"]}])
    w.hand_edit(w.vault / "Sources" / "contract.md", "title: Draft contract", "title: Signed contract")

    assert _resync(w) == 1
    assert "[[source/contract|Signed contract]]" in w.text(w.person_file("robin-vale"))


def test_resync_does_not_anchor_a_name_only_link_beside_a_stale_one(w: World) -> None:
    _acme(w)
    w.create("org", "zephyr", title="Zephyr")
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme", "Zephyr"])
    w.hand_edit(w.person_file("robin-vale"), "[[org/zephyr|Zephyr]]", "[[Zephyr]]")
    w.hand_edit(w.vault / "Orgs" / "acme.md", "title: Acme", "title: Acme Holdings")

    assert _resync(w) == 1
    text = w.text(w.person_file("robin-vale"))
    assert "[[org/acme|Acme Holdings]]" in text
    assert "[[Zephyr]]" in text


def test_resync_leaves_a_waiting_link_alone(w: World) -> None:
    w.create("person", "robin-vale", title="Robin Vale", employers=["Fabrikam"])
    assert _resync(w) == 0
    assert "- Fabrikam\n" in w.text(w.person_file("robin-vale"))


# --- graph-index: link fields become edges named after the field ----------------------


def test_an_anchored_field_link_and_its_old_name_only_spelling_are_keyed_apart(w: World) -> None:
    _acme(w)
    w.create("person", "robin-vale", title="Robin Vale", employers=["Acme"])
    w.create("person", "sam-okoro", title="Sam Okoro", employers=["Fabrikam"])
    w.hand_edit(w.person_file("sam-okoro"), "- Fabrikam", "- '[[Acme]]'")

    acme = "kay://entity/org/acme"
    assert w.edges("kay://entity/person/robin-vale", "employers") == [("org/acme", "wikilink", acme)]
    assert w.edges("kay://entity/person/sam-okoro", "employers") == [("Acme", "wikilink", acme)]


def test_a_missing_evidence_target_binds_later(w: World) -> None:
    w.create("person", "robin-vale", title="Robin Vale", statements=[{"content": "invoiced", "evidence": ["Future invoice"]}])
    (statement,) = [e.target_uri for e in w.c.graph.outgoing("kay://entity/person/robin-vale") if e.edge_type == "statements"]
    assert statement is not None
    assert w.edges(statement, "evidence") == [("Future invoice", "frontmatter_ref", None)]

    w.create("source", "future-invoice", title="Future invoice")

    assert w.edges(statement, "evidence") == [("Future invoice", "frontmatter_ref", "kay://entity/source/future-invoice")]
