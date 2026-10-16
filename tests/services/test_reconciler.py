"""Tests for the reconciler divergence scan."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.services.graph_indexer import index_vault
from a2kay.services.graph_store import GraphStore
from a2kay.services.indexes import IndexSet
from a2kay.services.reconciler import reconcile, scan
from tests._helpers import statements_field

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.events import ChangeOp


def _schemas() -> dict[str, EntityType]:
    return {"note": EntityType(id=IdSpec(type="slug"), name="note", file_pattern="Notes/{slug}.md", shape="leaf")}


@dataclass
class _Types:
    """The narrowest ``SchemaSource``: these tests have no ``OntologyStore``."""

    schemas: dict[str, EntityType]


def _indexes(vault: Path, schemas: dict[str, EntityType], store: GraphStore) -> IndexSet:
    """Graph only — no ``SearchStore`` here, so no search index is registered."""
    return IndexSet.of(vault, _Types(schemas), store, None)


def _write(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nid: {path.stem}\ntype: note\n---\n{body}", encoding="utf-8")


def test_created_file_is_reported_and_indexed(tmp_path: Path) -> None:
    schemas = _schemas()
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)  # empty
        _write(tmp_path / "Notes" / "idea.md", "obsidian created me\n")
        report = scan(tmp_path, schemas, store)
        assert "Notes/idea.md" in report.created

        reconcile(tmp_path, schemas, store, _indexes(tmp_path, schemas, store))
        assert store.get_node("kay://entity/note/idea") is not None


def test_orphan_reported_not_moved(tmp_path: Path) -> None:
    schemas = _schemas()
    orphan = tmp_path / "loose" / "thing.md"
    orphan.parent.mkdir(parents=True)
    orphan.write_text("---\nid: x\n---\nbody\n", encoding="utf-8")
    with GraphStore.open(":memory:") as store:
        report = scan(tmp_path, schemas, store)
        assert "loose/thing.md" in report.orphan
        # File is left exactly where it was.
        assert orphan.exists()


def test_modified_file_detected(tmp_path: Path) -> None:
    schemas = _schemas()
    note = tmp_path / "Notes" / "a.md"
    _write(note, "v1\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        _write(note, "v2 changed\n")
        report = scan(tmp_path, schemas, store)
        assert "Notes/a.md" in report.modified


def test_deleted_file_detected_and_pruned(tmp_path: Path) -> None:
    schemas = _schemas()
    note = tmp_path / "Notes" / "gone.md"
    _write(note, "here\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        assert store.get_node("kay://entity/note/gone") is not None
        note.unlink()
        report = reconcile(tmp_path, schemas, store, _indexes(tmp_path, schemas, store))
        assert "Notes/gone.md" in report.deleted
        assert store.get_node("kay://entity/note/gone") is None


def test_deleting_owner_sweeps_its_reified_statement_nodes(tmp_path: Path) -> None:
    """Deleting a statements-bearing entity must not orphan its derived statement nodes.

    The owner's reified statement nodes (``derived_from = owner_uri``) are fileless: a
    reindex cannot re-sweep them once the owner's file is gone, so the delete path itself
    has to call ``delete_derived_from``. Regression for the delete-orphan bug.
    """
    company = EntityType(
        id=IdSpec(type="slug"),
        name="company",
        file_pattern="Companies/{slug}/README.md",
        shape="container",
        fields=(statements_field(),),
    )
    schemas = {"company": company}
    path = tmp_path / "Companies" / "acme" / "README.md"
    path.parent.mkdir(parents=True)
    path.write_text(
        "---\nid: acme\ntype: company\nstatements:\n  - content: a claim\n---\n",
        encoding="utf-8",
    )
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        derived = [n for n in store.all_nodes(visibility=FULL) if n.type == "statement"]
        assert len(derived) == 1
        owner_uri = "kay://entity/company/acme"

        path.unlink()
        reconcile(tmp_path, schemas, store, _indexes(tmp_path, schemas, store))

        assert store.get_node(owner_uri) is None
        assert [n for n in store.all_nodes(visibility=FULL) if n.type == "statement"] == []


def test_a2kay_config_tree_is_skipped(tmp_path: Path) -> None:
    schemas = _schemas()
    cfg = tmp_path / ".a2kay" / "templates" / "note.md"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("---\ntype: note\n---\ntemplate\n", encoding="utf-8")
    with GraphStore.open(":memory:") as store:
        report = scan(tmp_path, schemas, store)
        assert not any(p.startswith(".a2kay/") for p in report.orphan)


def _emit_collector() -> tuple[list[tuple[str, str, str, str]], Callable[[str, str, str, ChangeOp], None]]:
    """Returns (collected, callback) where callback(type_, id_, uri, op) appends a tuple."""
    collected: list[tuple[str, str, str, str]] = []

    def on_change(type_: str, id_: str, uri: str, op: ChangeOp) -> None:
        collected.append((type_, id_, uri, op))

    return collected, on_change


def test_reconcile_emits_created_event(tmp_path: Path) -> None:
    schemas = _schemas()
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)  # empty
        _write(tmp_path / "Notes" / "idea.md", "obsidian created me\n")
        collected, on_change = _emit_collector()

        reconcile(tmp_path, schemas, store, _indexes(tmp_path, schemas, store), on_change=on_change)

        assert ("note", "idea", "kay://entity/note/idea", "created") in collected


def test_reconcile_emits_modified_as_updated_event(tmp_path: Path) -> None:
    schemas = _schemas()
    note = tmp_path / "Notes" / "a.md"
    _write(note, "v1\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        _write(note, "v2 changed\n")
        collected, on_change = _emit_collector()

        reconcile(tmp_path, schemas, store, _indexes(tmp_path, schemas, store), on_change=on_change)

        assert ("note", "a", "kay://entity/note/a", "updated") in collected


def test_reconcile_emits_deleted_event_with_identity_before_prune(tmp_path: Path) -> None:
    schemas = _schemas()
    note = tmp_path / "Notes" / "gone.md"
    _write(note, "here\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        note.unlink()
        collected, on_change = _emit_collector()

        reconcile(tmp_path, schemas, store, _indexes(tmp_path, schemas, store), on_change=on_change)

        # The deleted event carries the vanished entity's identity (captured pre-prune)...
        assert ("note", "gone", "kay://entity/note/gone", "deleted") in collected
        # ...and the node is gone afterwards.
        assert store.get_node("kay://entity/note/gone") is None


def test_reconcile_emits_nothing_for_orphans(tmp_path: Path) -> None:
    schemas = _schemas()
    orphan = tmp_path / "loose" / "thing.md"
    orphan.parent.mkdir(parents=True)
    orphan.write_text("---\nid: x\n---\nbody\n", encoding="utf-8")
    with GraphStore.open(":memory:") as store:
        collected, on_change = _emit_collector()

        reconcile(tmp_path, schemas, store, _indexes(tmp_path, schemas, store), on_change=on_change)

        assert collected == []


def test_reconcile_without_callback_is_unchanged(tmp_path: Path) -> None:
    schemas = _schemas()
    _write(tmp_path / "Notes" / "idea.md", "x\n")
    with GraphStore.open(":memory:") as store:
        # Back-compat: no on_change kwarg still reconciles + indexes.
        reconcile(tmp_path, schemas, store, _indexes(tmp_path, schemas, store))
        assert store.get_node("kay://entity/note/idea") is not None


def test_scoped_scan_looks_only_at_the_given_paths(tmp_path: Path) -> None:
    """unblock-the-loop D1: the watcher's scan touches only its burst, never the vault."""
    schemas = _schemas()
    _write(tmp_path / "Notes" / "same.md", "v1\n")
    _write(tmp_path / "Notes" / "edited.md", "v1\n")
    _write(tmp_path / "Notes" / "elsewhere.md", "v1\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        _write(tmp_path / "Notes" / "edited.md", "v2\n")
        _write(tmp_path / "Notes" / "elsewhere.md", "v2, not in the burst\n")
        _write(tmp_path / "Notes" / "new.md", "fresh\n")
        (tmp_path / "Notes" / "same.md").unlink()

        report = scan(tmp_path, schemas, store, paths=["Notes/edited.md", "Notes/new.md", "Notes/same.md", "Notes/never.md"])

        assert (report.created, report.modified, report.deleted, report.orphan) == (
            ["Notes/new.md"],
            ["Notes/edited.md"],
            ["Notes/same.md"],
            [],
        )


def test_scoped_reconcile_prunes_a_removed_folder(tmp_path: Path) -> None:
    """The OS may report a removed folder, not its files: the nodes under it go."""
    schemas = _schemas()
    _write(tmp_path / "Notes" / "a.md", "a\n")
    _write(tmp_path / "Notes" / "b.md", "b\n")
    with GraphStore.open(":memory:") as store:
        index_vault(tmp_path, schemas, store)
        for note in (tmp_path / "Notes").iterdir():
            note.unlink()
        (tmp_path / "Notes").rmdir()

        report = reconcile(tmp_path, schemas, store, _indexes(tmp_path, schemas, store), paths=["Notes"])

        assert sorted(report.deleted) == ["Notes/a.md", "Notes/b.md"]
        assert store.all_nodes(visibility=FULL) == []
