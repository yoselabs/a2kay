"""Reparenting is an update (entity-crud "Reparenting is an update").

``update(ref, version, parent=…)`` places the entity under the new parent. It keeps the
entity's ``ref`` and its links — links are id-anchored, so no referrer is rewritten — and
the result carries no path. A stale ``version`` on an update whose only change is the
parent is refused like any other stale write (optimistic-concurrency).

The relocation moves what the type's shape says it owns, and nothing more. ``_relocate``
once decided container-ness by comparing filenames, and since reparenting keeps the
basename, every ``{parent_path}``-rooted LEAF looked folder-rooted: the directory holding
it — with every sibling in it — was moved instead of the file. The kernel pack declares
both shapes under ``{parent_path}``: ``artifact`` is ``{parent_path}/artifacts/{slug}.md``
(leaf) and ``register`` is ``{parent_path}/registers/{slug}/README.md`` (container).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import VersionConflictError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

STALE = "sha256:0000000000000000000000000000000000000000000000000000000000000000"


def _setup(tmp_path: Path) -> tuple[EntityRouter, Path]:
    v = build_vault(tmp_path, pack="kernel")
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    run(entity.create(type_="project", id_="alpha", title="Alpha"))
    run(entity.create(type_="project", id_="beta", title="Beta"))
    return entity, v.layout.vault_root


def _reparent(entity: EntityRouter, ref: str, parent: str) -> None:
    version = run(entity.read(ref=ref)).meta.version
    run(entity.update(ref=ref, version=version, parent=parent))


# --- what the spec promises --------------------------------------------------------


def test_reparenting_keeps_the_ref_and_the_links(tmp_path: Path) -> None:
    entity, root = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", title="Deck", parent="project/alpha"))
    run(entity.create(type_="note", title="Fabrikam pitch", body="Built on [[artifact/deck]].\n"))
    referrer = root / "Notes/fabrikam-pitch.md"
    before = referrer.read_bytes()
    version = run(entity.read(ref="artifact/deck")).meta.version

    out = run(entity.update(ref="artifact/deck", version=version, parent="project/beta"))

    assert out.ref == "artifact/deck"
    assert out.changed is True
    assert not {"path", "new_path", "old_path"} & set(out.model_dump())
    read = run(entity.read(ref="artifact/deck"))
    assert read.ancestors[-1].ref == "project/beta"
    assert [(r.ref, r.edge, r.dir) for r in read.links] == [("note/fabrikam-pitch", "mention", "in")]
    assert referrer.read_bytes() == before, "a referrer was rewritten"


def test_a_stale_version_on_a_parent_only_update_is_a_conflict(tmp_path: Path) -> None:
    entity, root = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", title="Deck", parent="project/alpha"))
    actual = run(entity.read(ref="artifact/deck")).meta.version

    with pytest.raises(VersionConflictError) as exc:
        run(entity.update(ref="artifact/deck", version=STALE, parent="project/beta"))

    assert exc.value.code == "version_conflict"
    assert exc.value.details["expected"] == STALE
    assert exc.value.details["actual"] == actual
    current = exc.value.details["current"]
    assert current["ref"] == "artifact/deck"
    assert current["meta"]["version"] == actual
    assert (root / "Projects/alpha/artifacts/deck.md").exists(), "a refused reparent moved the file"
    assert run(entity.read(ref="artifact/deck")).ancestors[-1].ref == "project/alpha"


# --- the shape decides what moves --------------------------------------------------


def test_reparenting_a_leaf_leaves_its_siblings_where_they_are(tmp_path: Path) -> None:
    entity, root = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", title="Deck", parent="project/alpha"))
    run(entity.create(type_="artifact", id_="memo", title="Memo", parent="project/alpha"))

    _reparent(entity, "artifact/deck", "project/beta")

    assert (root / "Projects/beta/artifacts/deck.md").exists()
    assert (root / "Projects/alpha/artifacts/memo.md").exists(), "a sibling rode along with the reparent"
    assert not (root / "Projects/beta/artifacts/memo.md").exists()
    assert not (root / "Projects/alpha/artifacts/deck.md").exists()


def test_reparenting_a_leaf_into_an_occupied_directory_works(tmp_path: Path) -> None:
    """The same bug's second face: with a directory already at the destination the
    directory-level ``replace`` fails mid-verb instead of carrying siblings."""
    entity, root = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", title="Deck", parent="project/alpha"))
    run(entity.create(type_="artifact", id_="brief", title="Brief", parent="project/beta"))

    _reparent(entity, "artifact/deck", "project/beta")

    assert (root / "Projects/beta/artifacts/deck.md").exists()
    assert (root / "Projects/beta/artifacts/brief.md").exists()


def test_reparenting_a_container_carries_its_nested_children(tmp_path: Path) -> None:
    entity, root = _setup(tmp_path)
    run(entity.create(type_="register", id_="risks", title="Risks", parent="project/alpha"))
    nested = root / "Projects/alpha/registers/risks/notes.md"
    nested.write_text("nested\n")

    _reparent(entity, "register/risks", "project/beta")

    assert (root / "Projects/beta/registers/risks/README.md").exists()
    assert (root / "Projects/beta/registers/risks/notes.md").read_text() == "nested\n"
    assert not (root / "Projects/alpha/registers/risks").exists()
