"""One set of attachment rules, both entity stores (attachments-behind-a-blob-store D2-D4).

The same bytes, name and role attached through the vault store and the in-memory store
return the same entry and are refused for the same reasons.
"""

from __future__ import annotations

import hashlib
import unicodedata
from typing import TYPE_CHECKING

import pytest

from a2kay.core.files import frontmatter_io
from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.typed_errors import A2KayError
from a2kay.core.uri import ref as entity_ref
from a2kay.services.entity.memory import MemoryEntityStore
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.validation import ValidationService
from tests._helpers import dig, maps
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.entity import AttachmentEntry
    from a2kay.core.uri import EntityURI
    from a2kay.services.entity.store import EntityStore

PDF = b"%PDF-1.7\n\x00\x01binary"
REF = entity_ref("project", "136")


def _stores(tmp_path: Path) -> tuple[VaultEntityStore, MemoryEntityStore]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    vault = VaultEntityStore(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance=v.instance)
    memory = MemoryEntityStore(ontology=v.ontology, validation=validation)
    for store in (vault, memory):
        store.create("project", id_="136", fields={"title": "First"}, body="Notes.\n")
    return vault, memory


def _entries(store: EntityStore, ref: EntityURI) -> list[AttachmentEntry]:
    meta = store.get(ref).meta
    assert meta is not None
    return meta.attachments


def _version(store: EntityStore, ref: EntityURI) -> str:
    meta = store.get(ref).meta
    assert meta is not None
    return meta.version


@pytest.fixture(params=["vault", "memory"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> EntityStore:
    vault, memory = _stores(tmp_path)
    return vault if request.param == "vault" else memory


def test_both_stores_record_the_same_entry(tmp_path: Path) -> None:
    vault, memory = _stores(tmp_path)

    from_vault = vault.attach(REF, data=PDF, name="deck.pdf", role="source")
    from_memory = memory.attach(REF, data=PDF, name="deck.pdf", role="source")

    assert from_vault == from_memory
    assert _entries(vault, REF) == _entries(memory, REF)
    assert vault.describe_attachment(REF, "deck.pdf") == memory.describe_attachment(REF, "deck.pdf")


def test_the_entry_carries_the_hash_of_the_stored_bytes(store: EntityStore) -> None:
    entry = store.attach(REF, data=PDF, name="deck.pdf")

    assert entry.sha256 == hashlib.sha256(PDF).hexdigest()
    recorded = _entries(store, REF)[0]
    assert list(recorded.stored()) == ["name", "media_type", "size", "sha256", "role", "projection"]
    assert recorded.sha256 == entry.sha256


def test_a_decomposed_name_is_stored_composed(store: EntityStore) -> None:
    entry = store.attach(REF, data=PDF, name=unicodedata.normalize("NFD", "Résumé.pdf"))

    composed = unicodedata.normalize("NFC", "Résumé.pdf")
    assert entry.name == composed
    assert store.read_attachment(REF, composed).data == PDF


def test_a_case_twin_is_refused(store: EntityStore) -> None:
    store.attach(REF, data=PDF, name="Report.pdf")

    with pytest.raises(A2KayError) as refused:
        store.attach(REF, data=b"%PDF other", name="report.pdf")

    assert refused.value.code == "attachment_name_collision"
    assert store.read_attachment(REF, "Report.pdf").data == PDF
    assert len(_entries(store, REF)) == 1


def test_binary_bytes_under_a_text_name_are_refused(store: EntityStore) -> None:
    with pytest.raises(A2KayError) as refused:
        store.attach(REF, data=b"a,b\n\x00\x01", name="data.csv")

    assert refused.value.code == "attachment_binary_as_text"
    assert _entries(store, REF) == []


@pytest.mark.parametrize(
    ("data", "name"),
    [
        pytest.param(b"MZ\x00", "tool.exe", id="disallowed-media-type"),
        pytest.param(PDF, "../evil.pdf", id="traversal-name"),
    ],
)
def test_an_invalid_name_is_refused_by_both(store: EntityStore, data: bytes, name: str) -> None:
    with pytest.raises(A2KayError) as refused:
        store.attach(REF, data=data, name=name)

    assert refused.value.code == "invalid_argument"


@pytest.mark.parametrize(
    ("name", "pattern"), [(".env", ".env"), ("id_rsa", "id_rsa"), ("server.pem", "*.pem"), ("credentials.json", "credentials.json")]
)
def test_a_secret_file_name_is_refused_by_both_before_anything_is_written(store: EntityStore, name: str, pattern: str) -> None:
    """secret-names: before the media-type check, so `.env` is not told it is an unknown type."""
    with pytest.raises(A2KayError) as refused:
        store.attach(REF, data=b"SAMPLE=1\n", name=name)

    assert refused.value.code == "secret_file_name"
    assert refused.value.details == {"name": name, "pattern": pattern, "argument": "name"}
    assert "rename" in str(refused.value)
    assert _entries(store, REF) == []


@pytest.mark.parametrize("name", ["token.png", "secret-plan.pdf", "meeting-token-notes.txt"])
def test_a_name_that_only_mentions_a_secret_attaches(store: EntityStore, name: str) -> None:
    data = b"Ship on Friday.\n" if name.endswith(".txt") else PDF
    entry = store.attach(REF, data=data, name=name)

    assert entry.name == name


def test_a_note_named_like_a_secret_file_is_not_created(tmp_path: Path) -> None:
    vault, _memory = _stores(tmp_path)
    # A slug or a number is never a secret file's name (`.env` is no slug: invalid_id); a given id may be one.
    keys = EntityType(name="key", id=IdSpec(type="given"), file_pattern="Keys/{id}.md", shape="leaf", when_to_use="A key.")
    vault._ontology.upsert(keys)

    with pytest.raises(A2KayError) as refused:
        vault.create("key", id_=".env", fields={"title": "Settings"})  # Keys/.env.md

    assert refused.value.code == "secret_file_name"
    assert refused.value.details["argument"] == "id"
    assert not list((tmp_path / "vault").rglob(".env*"))


def test_attaching_identical_bytes_again_changes_nothing(store: EntityStore) -> None:
    store.attach(REF, data=PDF, name="deck.pdf")
    before = _version(store, REF)

    store.attach(REF, data=PDF, name="deck.pdf")

    assert _version(store, REF) == before


def test_identical_bytes_are_not_rewritten_on_disk(tmp_path: Path) -> None:
    vault, _memory = _stores(tmp_path)
    vault.attach(REF, data=PDF, name="deck.pdf")
    note = tmp_path / "vault" / vault.locate(REF)
    stored = note.parent / "attachments" / "deck.pdf"
    stamps = (note.stat().st_mtime_ns, stored.stat().st_mtime_ns)

    vault.attach(REF, data=PDF, name="deck.pdf")

    assert (note.stat().st_mtime_ns, stored.stat().st_mtime_ns) == stamps
    assert dig(frontmatter_io.read(note).frontmatter, "attachments", 0, "sha256") == hashlib.sha256(PDF).hexdigest()


def test_an_entry_without_a_hash_still_downloads(tmp_path: Path) -> None:
    vault, _memory = _stores(tmp_path)
    vault.attach(REF, data=PDF, name="deck.pdf")
    note = tmp_path / "vault" / vault.locate(REF)
    doc = frontmatter_io.read(note)
    old = [{k: v for k, v in e.items() if k != "sha256"} for e in maps(doc.frontmatter["attachments"])]
    frontmatter_io.write(note, doc.with_frontmatter({**doc.frontmatter, "attachments": old}))

    assert vault.read_attachment(REF, "deck.pdf").data == PDF


def test_moving_a_leaf_entity_carries_its_attachments(tmp_path: Path) -> None:
    vault, _memory = _stores(tmp_path)
    vault.create("project", id_="137", fields={"title": "Fabrikam"}, body="Notes.\n")
    deck = entity_ref("doc", "deck")
    vault.create("doc", id_="deck", parent=entity_ref("project", "136"), fields={"title": "Deck"})
    vault.attach(deck, data=PDF, name="deck.pdf")
    old = tmp_path / "vault" / vault.locate(deck)

    vault.move(deck, parent=entity_ref("project", "137"))

    assert not old.with_suffix(".attachments").exists()
    assert vault.read_attachment(deck, "deck.pdf").data == PDF


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param("deck.pdf", "deck.pdf.md", id="a-name-another-attachments-projection-takes"),
        pytest.param("brief.html.md", "brief.html", id="a-file-whose-projection-would-overwrite-an-attachment"),
    ],
)
def test_an_attachment_and_a_projection_never_share_a_file_by_both(store: EntityStore, first: str, second: str) -> None:
    """ADR 0054: a projection sits beside its attachment as `{name}.md`, written by the server alone."""
    store.attach(REF, data=PDF if first.endswith(".pdf") else b"<p>brief</p>\n", name=first)

    with pytest.raises(A2KayError) as refused:
        store.attach(REF, data=b"Not the projection.\n" if second.endswith(".md") else b"<p>brief</p>\n", name=second)

    assert refused.value.code == "attachment_name_collision"
    assert [e.name for e in _entries(store, REF)] == [first]
