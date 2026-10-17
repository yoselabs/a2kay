"""One suite, both adapters (a2kay-641.2).

The store's contract is written once and run against the filesystem adapter and the
in-memory one, rather than as two test files that drift. One adapter is a hypothetical
seam; two are a real one, and only a shared suite keeps the second honest.

Anything that depends on a derived index — backlinks, containment, `entity.list` — is
absent on purpose: `MemoryEntityStore` derives none, and faking that would mean a second
indexer that could disagree with the real one.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core import frontmatter_io
from a2kay.core.entity import SERVER_OWNED, Entity, Projection
from a2kay.core.link import Link
from a2kay.core.typed_errors import ServerOwnedKeyError, VersionConflictError
from a2kay.core.uri import EntityURI
from a2kay.core.uri import ref as entity_ref
from a2kay.services.entity_store import CreateOutcome, MoveOutcome
from a2kay.services.entity_store_memory import MemoryEntityStore
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.validation import ValidationService
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.entity_store import EntityStore

COMMENTED = """---
# why this note exists
id: "136"
type: project
title: First  # the author's own spelling
status: open
---
Body text.
"""


@pytest.fixture(params=["vault", "memory"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> EntityStore:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    if request.param == "vault":
        return VaultEntityStore(
            vault_root=v.layout.vault_root,
            ontology=v.ontology,
            validation=validation,
            graph=v.graph,
            instance=v.instance,
        )
    return MemoryEntityStore(ontology=v.ontology, validation=validation)


def _version(entity: Entity) -> str:
    assert entity.meta is not None
    return entity.meta.version


def _new(store: EntityStore, id_: str = "136"):
    return store.create("project", id_=id_, fields={"title": "First", "status": "open"}, body="Body text.")


def test_create_then_get_round_trips(store: EntityStore) -> None:
    created = _new(store).entity
    fetched = store.get(entity_ref("project", "136"))
    assert fetched.type == "project"
    assert fetched.id == "136"
    assert fetched.title == "First"
    assert _version(fetched) == _version(created)
    assert store.locate(fetched.ref), "the store says where it put the entity"


def test_a_patch_leaves_untouched_keys_alone(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    outcome = store.save(ref, fields={"status": "closed"})
    assert outcome.changed
    after = store.get(ref)
    assert after.fields["status"] == "closed"
    assert after.fields["title"] == "First"
    assert after.body == "Body text."


def test_a_null_removes_only_what_it_names(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    store.save(ref, fields={"status": None})
    after = store.get(ref)
    assert "status" not in after.fields
    assert after.fields["title"] == "First"


_EXTRA = {"source": "Acme wiki", "rows": {"a": 1, "b": 2}, "topics": ["x", "y"]}


def _with_extra(store: EntityStore, extra: dict[str, Any]) -> EntityURI:
    store.create("project", id_="1", fields={"title": "First", "extra": extra}, body="Notes.\n")
    return entity_ref("project", "1")


@pytest.mark.parametrize(
    ("sent", "expected"),
    [
        # extra-merges-on-update: a plain read leaves extra out, so a write of one key must not drop the rest.
        pytest.param(
            {"extra": {"reviewed": True, "rows": {"c": 3}, "topics": ["z"]}},
            {"source": "Acme wiki", "rows": {"a": 1, "b": 2, "c": 3}, "topics": ["z"], "reviewed": True},
            id="merges-by-key-and-keeps-what-was-not-sent",
        ),
        pytest.param(
            {"extra": {"source": None, "rows": {"a": None}}},
            {"rows": {"b": 2}, "topics": ["x", "y"]},
            id="a-null-removes-that-key-at-any-depth",
        ),
        pytest.param({"status": "closed"}, _EXTRA, id="a-write-without-extra-leaves-it-alone"),
    ],
)
def test_extra_merges_by_key_and_keeps_what_was_not_sent(store: EntityStore, sent: dict[str, Any], expected: dict[str, Any]) -> None:
    ref = _with_extra(store, _EXTRA)
    store.save(ref, fields=sent)
    assert store.get(ref).fields["extra"] == expected


def test_removing_the_last_key_of_extra_removes_extra(store: EntityStore) -> None:
    ref = _with_extra(store, {"source": "Acme wiki"})
    store.save(ref, fields={"extra": {"source": None}})
    assert "extra" not in store.get(ref).fields


def test_extra_on_an_entity_without_one_drops_the_nulls(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    store.save(ref, fields={"extra": {"kept": 1, "gone": None}})
    assert store.get(ref).fields["extra"] == {"kept": 1}


def test_a_null_in_extra_reaches_the_file(tmp_path: Path) -> None:
    """The file store writes through yaml-merge; the deleted key must leave the bytes, not just the dict."""
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    store = VaultEntityStore(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance)
    ref = _with_extra(store, {"source": "Acme wiki", "rows": {"a": 1, "b": 2}})
    store.save(ref, fields={"extra": {"rows": {"a": None}}})
    text = (v.layout.vault_root / store.locate(ref)).read_text(encoding="utf-8")
    assert "a: 1" not in text
    assert "b: 2" in text
    assert "source: Acme wiki" in text


def test_an_identical_write_changes_nothing_and_says_so(store: EntityStore) -> None:
    """The flag exists because an agent re-sending its own output is ordinary."""
    _new(store)
    ref = entity_ref("project", "136")
    before = _version(store.get(ref))
    outcome = store.save(ref, fields={"title": "First"}, body="Body text.")
    assert outcome.changed is False
    assert _version(store.get(ref)) == before, "an unchanged write must not bump the version"


def test_a_real_edit_reports_a_change(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    assert store.save(ref, fields={"title": "Second"}).changed is True


def test_a_stale_precondition_is_refused(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    store.save(ref, fields={"status": "closed"})
    with pytest.raises(VersionConflictError):
        store.save(ref, fields={"status": "reopened"}, if_version="0" * 64)


@pytest.mark.parametrize("verb", ["save", "remove", "move"])
def test_a_stale_version_hands_back_what_won(store: EntityStore, tmp_path: Path, verb: str) -> None:
    """optimistic-concurrency: every precondition write refuses with the entity as it is
    now, on both adapters, and writes nothing anywhere (error-catalogue D5)."""
    _new(store)
    ref = entity_ref("project", "136")
    won = store.save(ref, fields={"status": "closed"}).entity
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*") if p.is_file() and ".a2kay" not in p.parts)
    stale = "0" * 64
    attempts = {
        "save": lambda: store.save(ref, fields={"status": "reopened"}, if_version=stale),
        "remove": lambda: store.remove(ref, if_version=stale),
        "move": lambda: store.move(ref, parent=None, if_version=stale),
    }
    with pytest.raises(VersionConflictError) as exc:
        attempts[verb]()
    assert exc.value.details == {"expected": stale, "actual": _version(won)}
    assert exc.value.current is not None
    assert _version(exc.value.current) == _version(won)
    assert exc.value.current.fields["status"] == "closed"
    assert store.get(ref).fields["status"] == "closed"
    after = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*") if p.is_file() and ".a2kay" not in p.parts)
    assert after == before, "a refused write leaves no file behind"


def test_force_bypasses_the_precondition(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    assert store.save(ref, fields={"status": "closed"}, if_version="0" * 64, force=True).changed is True


def test_remove_makes_the_entity_gone(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    assert store.exists(ref)
    store.remove(ref)
    assert not store.exists(ref)


def test_attaching_the_same_name_twice_upserts(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    store.attach(ref, data=b"V1", name="report.pdf", media_type="application/pdf", role="supporting")
    store.attach(ref, data=b"VERSION-2", name="report.pdf", media_type="application/pdf", role="source")
    meta = store.get(ref).meta
    assert meta is not None
    assert [e.name for e in meta.attachments] == ["report.pdf"]
    assert store.read_attachment(ref, "report.pdf").data == b"VERSION-2"


def test_the_write_scope_is_mutually_exclusive(store: EntityStore) -> None:
    """Two writers cannot be inside at once — the property the whole verb relies on."""
    order: list[str] = []

    async def writer(tag: str) -> None:
        async with store.write():
            order.append(f"{tag}-in")
            await asyncio.sleep(0)
            order.append(f"{tag}-out")

    async def both() -> None:
        await asyncio.gather(writer("a"), writer("b"))

    asyncio.run(both())
    assert order in (["a-in", "a-out", "b-in", "b-out"], ["b-in", "b-out", "a-in", "a-out"])


# --- the filesystem adapter's own promises ----------------------------------


def test_a_comment_on_an_untouched_key_survives_a_one_key_write(tmp_path: Path) -> None:
    """The reason writes are patches at all: `with_frontmatter` deletes every key it is
    not handed, comments included, and four call sites used to have to remember that."""
    v = build_vault(tmp_path)
    store = VaultEntityStore(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph),
        graph=v.graph,
        instance=v.instance,
    )
    _new(store)
    path = v.layout.vault_root / store.locate(entity_ref("project", "136"))
    path.write_text(COMMENTED, encoding="utf-8")

    store.save(entity_ref("project", "136"), fields={"status": "closed"})

    text = path.read_text(encoding="utf-8")
    assert "# why this note exists" in text
    assert "# the author's own spelling" in text
    assert "status: closed" in text


def test_minting_refuses_rather_than_clobbers_an_unindexed_file(tmp_path: Path) -> None:
    """Minting asks the graph, so it cannot see a file that exists and was never indexed.

    That trade is only safe because the path check still fires: the create is refused
    loudly instead of overwriting someone's file.
    """
    v = build_vault(tmp_path)
    store = VaultEntityStore(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph),
        graph=v.graph,
        instance=v.instance,
    )
    _new(store, "1")
    # A second project on disk that no index has ever seen.
    stray = v.layout.vault_root / "Projects" / "002-stray" / "README.md"
    stray.parent.mkdir(parents=True, exist_ok=True)
    frontmatter_io.write(stray, frontmatter_io.parse("---\ntype: project\ntitle: Stray\n---\n"))
    v.graph.delete_node(str(entity_ref("project", "2")))

    with pytest.raises(Exception, match="id_exists"):
        store.create("project", fields={"title": "Clash"}, body="Notes.\n")
    assert stray.read_text(encoding="utf-8").count("Stray") == 1, "the unindexed file is untouched"


# --- entity-is-fields-and-meta: the protocol both adapters share ------------------


@pytest.mark.parametrize("key", sorted(SERVER_OWNED))
def test_a_write_naming_a_server_owned_key_is_refused(store: EntityStore, key: str) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    with pytest.raises(ServerOwnedKeyError, match="server_owned_key"):
        store.save(ref, fields={key: "x"})
    with pytest.raises(ServerOwnedKeyError, match="server_owned_key"):
        store.save(ref, fields={key: None})
    with pytest.raises(ServerOwnedKeyError, match="server_owned_key"):
        store.create("project", id_="137", fields={"title": "Other", key: "x"}, body="Notes.\n")


def test_fields_hold_the_authors_data_and_meta_the_servers(store: EntityStore) -> None:
    entity = _new(store).entity
    assert entity.fields == {"title": "First", "status": "open"}
    assert entity.meta is not None
    assert entity.meta.created is not None
    assert entity.meta.updated is not None
    assert entity.meta.uri == "kay://entity/project/136"


def test_both_adapters_hold_a_link_field_as_a_link(store: EntityStore) -> None:
    store.create(
        "project", id_="136", fields={"title": "First", "client": "[[company/acme|Acme]]", "research": ["Agents"]}, body="Notes.\n"
    )
    fields = store.get(entity_ref("project", "136")).fields
    assert fields["client"] == Link(ref=EntityURI(type="company", id="acme"), text="Acme")
    assert fields["research"] == [Link(ref=None, text="Agents")]


def test_anchoring_rides_on_a_real_change_only(store: EntityStore) -> None:
    store.create("project", id_="136", fields={"title": "First", "status": "open", "client": "[[Acme]]"}, body="Notes.\n")
    ref = entity_ref("project", "136")
    anchored = {"client": Link(ref=EntityURI(type="company", id="acme"), text="Acme")}

    assert store.save(ref, fields={"status": "open"}, anchored=anchored).changed is False
    assert store.get(ref).fields["client"] == Link(ref=None, text="Acme")

    assert store.save(ref, fields={"status": "done"}, anchored=anchored).changed is True
    assert store.get(ref).fields["client"] == anchored["client"]


def test_set_projection_records_projection_meta(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    outcome = store.set_projection(ref, Projection(status="done", engine="markitdown", fidelity="high"))
    assert outcome.changed
    meta = store.get(ref).meta
    assert meta is not None
    assert meta.projection == Projection(status="done", engine="markitdown", fidelity="high")
    assert "projection_status" not in store.get(ref).fields


def test_locate_names_where_the_entity_is(store: EntityStore) -> None:
    _new(store)
    assert store.locate(entity_ref("project", "136")) == "Projects/136-first/README.md"


def test_a_move_outcome_carries_only_the_entity(store: EntityStore) -> None:
    assert set(MoveOutcome.model_fields) == {"entity"}
    assert set(CreateOutcome.model_fields) == {"entity", "companions", "warnings"}


def test_both_adapters_return_equal_entities(tmp_path: Path) -> None:
    """Two backends behind one surface return the same types (AGENTS.md §2) — and values.

    `meta.version` hashes each storage's own canonical form, and the stamps are clocks,
    so both are set aside; everything else must match after every step.
    """
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    vault = VaultEntityStore(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance)
    memory = MemoryEntityStore(ontology=v.ontology, validation=validation)
    ref = entity_ref("project", "136")

    def same(a: Entity, b: Entity) -> None:
        def strip(e: Entity) -> dict[str, object]:
            dumped = e.model_dump(exclude={"path"})
            dumped["meta"] = {k: v for k, v in dumped["meta"].items() if k not in {"version", "created", "updated"}}
            return dumped

        assert strip(a) == strip(b)

    same(
        vault.create("project", id_="136", fields={"title": "First", "status": "open"}, body="Body.\n").entity,
        memory.create("project", id_="136", fields={"title": "First", "status": "open"}, body="Body.\n").entity,
    )
    same(vault.get(ref), memory.get(ref))
    same(vault.save(ref, fields={"status": "closed"}).entity, memory.save(ref, fields={"status": "closed"}).entity)
    projection = Projection(status="pending")
    same(vault.set_projection(ref, projection).entity, memory.set_projection(ref, projection).entity)
    vault.remove(ref)
    memory.remove(ref)
    assert not vault.exists(ref)
    assert not memory.exists(ref)


# --- the file storage's own promises (entity-is-fields-and-meta 3.4) --------------


def test_a_one_field_write_keeps_comments_and_an_unreadable_created_and_drops_a_stale_parent(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    store = VaultEntityStore(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph),
        graph=v.graph,
        instance=v.instance,
    )
    _new(store)
    ref = entity_ref("project", "136")
    path = v.layout.vault_root / store.locate(ref)
    path.write_text(COMMENTED.replace("status: open\n", "status: open\ncreated: last spring\nparent: project/9\n"), encoding="utf-8")

    entity = store.get(ref)
    assert entity.meta is not None
    assert entity.meta.created is None, "an unreadable created reads as absent"
    assert "parent" not in entity.fields

    store.save(ref, fields={"status": "closed"})

    text = path.read_text(encoding="utf-8")
    assert "# why this note exists" in text
    assert "created: last spring" in text, "the store only rewrites what a write names"
    assert "parent:" not in text
    assert "status: closed" in text
