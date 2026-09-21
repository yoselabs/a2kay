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
from typing import TYPE_CHECKING

import pytest

from a2kay.core import frontmatter_io
from a2kay.core.typed_errors import VersionConflictError
from a2kay.core.uri import ref as entity_ref
from a2kay.services.entity_store import VaultEntityStore
from a2kay.services.entity_store_memory import MemoryEntityStore
from a2kay.services.validation import ValidationService
from a2kay.wire.models import EntityRead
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
    validation = ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph)
    if request.param == "vault":
        return VaultEntityStore(
            vault_root=v.layout.vault_root,
            ontology=v.ontology,
            validation=validation,
            graph=v.graph,
            instance=v.instance,
        )
    return MemoryEntityStore(ontology=v.ontology, validation=validation)


def _new(store: EntityStore, id_: str = "136"):
    return store.create("project", id_=id_, slug="a2kay", set={"title": "First", "status": "open"}, body="Body text.")


def test_create_then_get_round_trips(store: EntityStore) -> None:
    created = _new(store).entity
    fetched = store.get(entity_ref("project", "136"))
    assert fetched.type == "project"
    assert fetched.id == "136"
    assert fetched.title == "First"
    assert fetched.version == created.version
    assert fetched.path, "the store returns where it put the entity"


def test_a_patch_leaves_untouched_keys_alone(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    outcome = store.save(ref, set={"status": "closed"})
    assert outcome.changed
    after = store.get(ref)
    assert after.frontmatter["status"] == "closed"
    assert after.frontmatter["title"] == "First"
    assert after.body == "Body text."


def test_unset_removes_only_what_it_names(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    store.save(ref, unset=["status"])
    after = store.get(ref)
    assert "status" not in after.frontmatter
    assert after.frontmatter["title"] == "First"


def test_an_identical_write_changes_nothing_and_says_so(store: EntityStore) -> None:
    """The flag exists because an agent re-sending its own output is ordinary."""
    _new(store)
    ref = entity_ref("project", "136")
    before = store.get(ref).version
    outcome = store.save(ref, set={"title": "First"}, body="Body text.")
    assert outcome.changed is False
    assert store.get(ref).version == before, "an unchanged write must not bump the version"


def test_a_real_edit_reports_a_change(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    assert store.save(ref, set={"title": "Second"}).changed is True


def test_a_stale_precondition_is_refused(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    store.save(ref, set={"status": "closed"})
    with pytest.raises(VersionConflictError):
        store.save(ref, set={"status": "reopened"}, if_version="0" * 64)


def test_force_bypasses_the_precondition(store: EntityStore) -> None:
    _new(store)
    ref = entity_ref("project", "136")
    assert store.save(ref, set={"status": "closed"}, if_version="0" * 64, force=True).changed is True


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
    entries = store.get(ref).frontmatter["attachments"]
    assert [e["name"] for e in entries] == ["report.pdf"]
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
        validation=ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph),
        graph=v.graph,
        instance=v.instance,
    )
    _new(store)
    path = v.layout.vault_root / (store.get(entity_ref("project", "136")).path or "")
    path.write_text(COMMENTED, encoding="utf-8")

    store.save(entity_ref("project", "136"), set={"status": "closed"})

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
        validation=ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph),
        graph=v.graph,
        instance=v.instance,
    )
    _new(store, "1")
    # A second project on disk that no index has ever seen.
    stray = v.layout.vault_root / "Projects" / "2-stray" / "README.md"
    stray.parent.mkdir(parents=True, exist_ok=True)
    frontmatter_io.write(stray, frontmatter_io.parse("---\nid: '2'\ntype: project\ntitle: Stray\n---\n"))
    v.graph.delete_node(str(entity_ref("project", "2")))

    with pytest.raises(Exception, match="id_exists"):
        store.create("project", slug="stray", set={"title": "Clash"})
    assert stray.read_text(encoding="utf-8").count("Stray") == 1, "the unindexed file is untouched"


def test_an_entity_carries_its_authors_comments(tmp_path: Path) -> None:
    """A round trip through `Entity` must not strip the file.

    Pydantic's own `dict` validation rebuilds the mapping, which drops the comment
    attachments ruamel hangs off a `CommentedMap`. `Entity.frontmatter` is annotated with
    a pass-through validator for exactly this, so that `to_document()` is safe to have —
    without it, `frontmatter_io.write(path, entity.to_document())` would silently delete
    every comment in the file and read as the obvious thing to write.
    """
    v = build_vault(tmp_path)
    store = VaultEntityStore(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph),
        graph=v.graph,
        instance=v.instance,
    )
    _new(store)
    ref = entity_ref("project", "136")
    path = v.layout.vault_root / (store.get(ref).path or "")
    path.write_text(COMMENTED, encoding="utf-8")

    rendered = frontmatter_io.dump(store.get(ref).to_document())

    assert "# why this note exists" in rendered
    assert "# the author's own spelling" in rendered


def test_the_wire_shape_drops_them_again(tmp_path: Path) -> None:
    """And the comments stop at the wire, which is correct — MCP gets data, not YAML."""
    v = build_vault(tmp_path)
    store = VaultEntityStore(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph),
        graph=v.graph,
        instance=v.instance,
    )
    _new(store)
    ref = entity_ref("project", "136")
    path = v.layout.vault_root / (store.get(ref).path or "")
    path.write_text(COMMENTED, encoding="utf-8")
    entity = store.get(ref)

    on_wire = EntityRead(
        uri=entity.uri or "",
        type=entity.type,
        id=entity.id,
        path=entity.path or "",
        frontmatter=entity.frontmatter,
        body=entity.body,
        version=entity.version or "",
    )
    assert type(on_wire.frontmatter) is dict
