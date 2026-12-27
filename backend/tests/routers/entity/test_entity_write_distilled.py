"""EntityRouter.write_distilled — the overlay-write primitive (distilled-overlay).

Writes an entity's ``*.distilled.md`` sibling through the core: anchored on an
existing entity, audited, but un-indexed (no graph node, no search update) and
event-free (never reaches the trigger bus, so a regen can't self-loop).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.events import ChangeEvent, ChangeEventBus
from a2kay.core.sensitivity import FULL
from a2kay.core.typed_errors import NotFoundError
from a2kay.services.audit.middleware import AuditEmitter
from a2kay.services.audit.store import AuditStore
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.core.vault.layout import VaultLayout
    from a2kay.routers.entity import EntityRouter
    from a2kay.services.graph.store import GraphStore


class _SearchSpy:
    """Records update_file / remove_file so we can assert overlays are un-indexed."""

    def __init__(self) -> None:
        self.updated: list[str] = []
        self.removed: list[str] = []

    def build(self, vault: Path, schemas: dict[str, EntityType]) -> object:  # pragma: no cover - unused here
        del vault, schemas
        return None

    def is_built(self) -> bool:  # pragma: no cover - unused here
        return True

    def embed_pending(self) -> int:  # pragma: no cover - unused here
        return 0

    def update_files(self, vault: Path, rels: Sequence[str], schemas: dict[str, EntityType], reader: object = None) -> None:
        del vault, schemas, reader
        self.updated.extend(rels)

    def forget_files(self, is_gone: Callable[[str], bool]) -> None:  # pragma: no cover - unused here
        del is_gone

    def mark_rebuilt(self) -> None:  # pragma: no cover - unused here
        return None

    def remove_files(self, rels: Sequence[str]) -> None:  # pragma: no cover - unused here
        self.removed.extend(rels)

    def restamp(self, levels: object) -> None:
        """No chunk here carries a level."""


def _router(tmp_path: Path) -> tuple[EntityRouter, VaultLayout, GraphStore, list[ChangeEvent], _SearchSpy]:
    v = build_vault(tmp_path)
    layout, graph = v.layout, v.graph
    seen: list[ChangeEvent] = []
    bus = ChangeEventBus()
    bus.subscribe(seen.append)
    search = _SearchSpy()
    router = v.entity_router(search=search, events=bus)
    return router, layout, graph, seen, search


def test_write_distilled_creates_the_sibling_and_leaves_the_kernel_untouched(tmp_path: Path) -> None:
    router, layout, _graph, _seen, _search = _router(tmp_path)
    run(router.create(type_="profile", id_="me", title="Robin Vale"))
    kernel = layout.vault_root / "Profile" / "me.md"
    before = kernel.read_bytes()

    run(router.write_distilled(ref="profile/me", body="Robin is a pragmatic navigator."))

    overlay = layout.vault_root / "Profile" / "me.distilled.md"
    assert overlay.exists()
    assert "pragmatic navigator" in overlay.read_text(encoding="utf-8")
    # The kernel is byte-for-byte unchanged — only the sibling was written.
    assert kernel.read_bytes() == before


def test_write_distilled_derives_sibling_from_the_entity_file_stem(tmp_path: Path) -> None:
    router, layout, _graph, _seen, _search = _router(tmp_path)
    run(router.create(type_="project", id_="9", title="Proj", body="Notes.\n"))

    run(router.write_distilled(ref="project/9", body="distilled project view"))

    # project file is Projects/009-proj/README.md → overlay is README.distilled.md beside it.
    overlay = layout.vault_root / "Projects" / "009-proj" / "README.distilled.md"
    assert overlay.exists()
    assert "distilled project view" in overlay.read_text(encoding="utf-8")


def test_write_distilled_on_a_missing_anchor_is_not_found(tmp_path: Path) -> None:
    router, layout, _graph, _seen, _search = _router(tmp_path)
    with pytest.raises(NotFoundError):
        run(router.write_distilled(ref="project/ghost", body="x"))
    assert not (layout.vault_root / "Projects").exists()


def test_write_distilled_creates_no_graph_node_and_no_search_update(tmp_path: Path) -> None:
    router, _layout, graph, _seen, search = _router(tmp_path)
    run(router.create(type_="profile", id_="me", title="Robin Vale"))
    nodes_before = len(graph.all_nodes(visibility=FULL))
    search.updated.clear()

    run(router.write_distilled(ref="profile/me", body="overlay body"))

    assert len(graph.all_nodes(visibility=FULL)) == nodes_before
    assert search.updated == [], "overlay write must not touch the search index"


def test_write_distilled_publishes_no_change_event(tmp_path: Path) -> None:
    router, _layout, _graph, seen, _search = _router(tmp_path)
    run(router.create(type_="profile", id_="me", title="Robin Vale"))
    seen.clear()  # drop the create event; we only care about the overlay write

    run(router.write_distilled(ref="profile/me", body="overlay body"))

    assert seen == [], "overlay write must not reach the trigger bus"


def test_write_distilled_is_audited(tmp_path: Path) -> None:
    router, layout, _graph, _seen, _search = _router(tmp_path)
    audit = AuditStore.open(layout.audit_log)
    router.audit = AuditEmitter(store=audit, instance="kay-test")
    run(router.create(type_="profile", id_="me", title="Robin Vale"))

    run(router.write_distilled(ref="profile/me", body="overlay body"))

    rows = audit.query(verb="entity.write_distilled")
    assert any(r.verb == "entity.write_distilled" for r in rows)


def test_write_distilled_stores_plain_quotes_outside_code(tmp_path: Path) -> None:
    router, layout, _graph, _seen, _search = _router(tmp_path)
    run(router.create(type_="profile", id_="me", title="Robin Vale"))

    run(router.write_distilled(ref="profile/me", body='Robin said \\"go\\" and `\\"x\\"`.\n'))

    text = (layout.vault_root / "Profile" / "me.distilled.md").read_text(encoding="utf-8")
    assert 'Robin said "go" and `\\"x\\"`.' in text
