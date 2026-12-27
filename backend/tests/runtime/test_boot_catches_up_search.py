"""Boot brings search up to the vault, not only the graph.

A file edited or deleted while no server ran (a hand edit, a ``git pull``) used to get
its graph node refreshed by the boot pass while its search chunks stayed as they were;
every later reconcile compared against the refreshed graph, saw nothing to do, and the
chunks stayed stale until a full rebuild.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.core.sensitivity import FULL
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _vault_with_a_note(tmp_path: Path, body: str) -> tuple[Path, Path]:
    vault, config = tmp_path / "vault", tmp_path / "config"
    vault.mkdir()
    c = init_and_build("boot", vault_root=vault, config_root=config, plugin="kernel")
    try:
        run(c.entity_router.create(type_="note", id_="n1", title="N1", body=body))
        c.search.build(vault, c.ontology.schemas)
        assert c.search.lex("original", 5, visibility=FULL), "precondition: the note is in search"
    finally:
        c.close()
    return vault, config


def test_a_file_edited_while_no_server_ran_is_found_by_its_new_text(tmp_path: Path) -> None:
    vault, config = _vault_with_a_note(tmp_path, "the original wording\n")
    note = vault / "Notes" / "n1.md"
    note.write_text(note.read_text(encoding="utf-8").replace("the original wording", "a saxophone appeared"), encoding="utf-8")

    c = build_components("boot", vault_root=vault, config_root=config)
    try:
        assert c.search.lex("saxophone", 5, visibility=FULL), "boot refreshed the graph and left search stale"
        assert not c.search.lex("original", 5, visibility=FULL)
    finally:
        c.close()


def test_a_file_deleted_while_no_server_ran_leaves_search(tmp_path: Path) -> None:
    vault, config = _vault_with_a_note(tmp_path, "the original wording\n")
    (vault / "Notes" / "n1.md").unlink()

    c = build_components("boot", vault_root=vault, config_root=config)
    try:
        assert not c.search.lex("original", 5, visibility=FULL), "boot left a deleted file's chunks in search"
        assert c.graph.get_node("kay://entity/note/n1") is None
    finally:
        c.close()
