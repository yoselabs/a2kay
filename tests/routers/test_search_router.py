"""SearchRouter end-to-end through build_components (lazy build, reindex, surface)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.verb_derivation import derive_descriptors
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    proj = v / "Projects" / "007-rate-limiter"
    proj.mkdir(parents=True)
    (proj / "README.md").write_text(
        "---\nkind: project\ntitle: Rate Limiter\n---\n# Rate Limiter\n"
        "The token bucket algorithm handles burst traffic by refilling tokens at a fixed rate.\n",
        encoding="utf-8",
    )
    return v


def _components(tmp_path: Path) -> Components:
    return init_and_build("t", vault_root=_vault(tmp_path), config_root=tmp_path / "cfg", pack="k")


def test_search_is_on_mcp_with_bare_name(tmp_path: Path) -> None:
    c = _components(tmp_path)
    descriptors = derive_descriptors(c.search_router)
    assert len(descriptors) == 1
    d = descriptors[0]
    assert d.name == "search", f"expected bare canonical name, got {d.name}"
    assert "mcp" in d.expose


def test_router_count_respects_cap(tmp_path: Path) -> None:
    c = _components(tmp_path)
    slugs = {router.slug for router in c.routers}
    assert "search" in slugs
    assert len(slugs) <= 6  # ADR 0015/0023 top-level router cap


def test_lazy_build_then_search_returns_canonical_hit(tmp_path: Path) -> None:
    c = _components(tmp_path)
    res = asyncio.run(c.search_router.search(query="token bucket burst traffic"))
    assert res.items, "expected hits from lazy-built index"
    top = res.items[0]
    assert top.file.endswith("README.md")
    assert top.node_uri == "kay://entity/project/7"


def test_reindex_makes_new_content_searchable(tmp_path: Path) -> None:
    c = _components(tmp_path)
    vault = c.layout.vault_root
    # build the index once (lazy)
    asyncio.run(c.search_router.search(query="anything"))

    # add a new doc the index has not seen
    new = vault / "Projects" / "8-quasar-telemetry"
    new.mkdir(parents=True)
    (new / "README.md").write_text(
        "---\nkind: project\nid: 8\ntitle: Quasar Telemetry\n---\n# Quasar Telemetry\n"
        "Distributed tracing spans with the qzxw marker for correlation.\n",
        encoding="utf-8",
    )
    asyncio.run(c.admin_router.reindex())

    res = asyncio.run(c.search_router.search(query="qzxw distributed tracing spans"))
    assert any(h.file.endswith("8-quasar-telemetry/README.md") for h in res.items)


def test_create_is_immediately_searchable_without_manual_reindex(tmp_path: Path) -> None:
    c = _components(tmp_path)
    asyncio.run(c.search_router.search(query="warm the index"))  # lazy-build once

    asyncio.run(
        c.entity_router.create(
            type_="project",
            id_="11",
            slug="zephyr",
            frontmatter={"title": "Zephyr"},
            body="# Zephyr\nThe flonkulator subsystem coordinates blarnblock scheduling.\n",
        )
    )
    res = asyncio.run(c.search_router.search(query="flonkulator blarnblock scheduling"))
    assert any("11-zephyr" in h.file for h in res.items)


def test_delete_removes_from_search(tmp_path: Path) -> None:
    c = _components(tmp_path)
    asyncio.run(
        c.entity_router.create(
            type_="project",
            id_="12",
            slug="gone",
            frontmatter={"title": "Gone"},
            body="# Gone\nThe quizzaxis marker should disappear after delete.\n",
        )
    )
    before = asyncio.run(c.search_router.search(query="quizzaxis marker")).items
    assert any(h.file.endswith("12-gone/README.md") for h in before)
    asyncio.run(c.entity_router.delete(type_="project", id_="12", force=True))
    after = asyncio.run(c.search_router.search(query="quizzaxis marker")).items
    # the deleted entity's own file (README) is gone from search (its orphaned
    # timeline companion may linger — that is a2kay's delete semantics, not search's).
    assert not any(h.file.endswith("12-gone/README.md") for h in after)
