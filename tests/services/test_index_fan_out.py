"""Every write refreshes every derived model — the graph and search together.

Three bugs, one cause: the two read models were refreshed by separate calls, and
each call site made only the one its author was thinking about.

- ``reconcile`` re-derived the graph and never touched search. The fs-watcher runs
  it on every debounced out-of-band edit, so the whole Obsidian / ``git pull`` path
  left search stale indefinitely.
- ``entity.delete`` unlinked the file and ran the incremental indexer, which only
  upserts — so the node stayed, and ``query`` / ``backlinks`` / ``resolve`` kept
  answering with a deleted entity. Pruning existed only inside ``reconcile``.
- The attachment writers refreshed search and not the graph, while
  ``projection_status`` is the NODE column ``GraphStore.pending()`` queues on.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from a2kay.routers.admin import AdminRouter
from a2kay.routers.entity import EntityRouter
from a2kay.services.search.index import SearchStore
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, AdminRouter, SearchStore, Path]:
    v = build_vault(tmp_path, pack="kernel")
    search = SearchStore.open(v.layout.search_db)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(
        vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test", search=search
    )
    admin = AdminRouter(layout=v.layout, ontology=v.ontology, graph=v.graph, search=search, validation=validation)
    return entity, admin, search, v.layout.vault_root


def test_delete_prunes_the_node_it_removed_the_file_for(tmp_path: Path) -> None:
    entity, _admin, _search, _root = _setup(tmp_path)
    run(entity.create(type_="note", id_="n1", title="N1"))
    uri = "kay://entity/note/n1"
    assert entity._graph.get_node(uri) is not None

    run(entity.delete(ref="note/n1"))

    assert entity._graph.get_node(uri) is None, "the file is gone and the node is not"


def test_an_out_of_band_edit_refreshes_search_too(tmp_path: Path) -> None:
    entity, admin, search, root = _setup(tmp_path)
    run(entity.create(type_="note", id_="n1", title="N1", body="the original wording\n"))
    search.build(root, entity._ontology.schemas)
    assert search.lex("original", 5, visibility=FULL), "precondition: the original wording is indexed"

    # Straight to disk, the way Obsidian or a `git pull` writes.
    note = root / "Notes" / "n1.md"
    note.write_text(note.read_text().replace("the original wording", "a saxophone appeared"), encoding="utf-8")
    run(admin.reconcile())

    assert search.lex("saxophone", 5, visibility=FULL), "reconcile left the search chunks stale"


def test_an_out_of_band_delete_drops_the_file_from_search(tmp_path: Path) -> None:
    entity, admin, search, root = _setup(tmp_path)
    run(entity.create(type_="note", id_="n1", title="N1", body="a saxophone appeared\n"))
    search.build(root, entity._ontology.schemas)
    assert search.lex("saxophone", 5, visibility=FULL)

    (root / "Notes" / "n1.md").unlink()
    run(admin.reconcile())

    assert not search.lex("saxophone", 5, visibility=FULL), "reconcile left a deleted file's chunks behind"
