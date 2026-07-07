"""SearchRouter end-to-end through build_app (lazy build, reindex, surface)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from a2kay.app import build_app


def _vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    proj = v / "Projects" / "7-rate-limiter"
    proj.mkdir(parents=True)
    (proj / "README.md").write_text(
        "---\nkind: project\nid: 7\ntitle: Rate Limiter\n---\n# Rate Limiter\n"
        "The token bucket algorithm handles burst traffic by refilling tokens at a fixed rate.\n",
        encoding="utf-8",
    )
    return v


def _search_tool(app):
    tools = [t for t in app.tools() if t.router.slug == "search"]
    assert len(tools) == 1
    return tools[0]


def test_search_is_on_mcp_with_bare_name(tmp_path: Path) -> None:
    app = build_app("t", vault_root=_vault(tmp_path), config_root=tmp_path / "cfg", pack="k")
    tool = _search_tool(app)
    assert tool.name == "search", f"expected bare canonical name, got {tool.name}"
    assert "mcp" in tool.expose


def test_router_count_respects_cap(tmp_path: Path) -> None:
    app = build_app("t", vault_root=_vault(tmp_path), config_root=tmp_path / "cfg", pack="k")
    slugs = {t.router.slug for t in app.tools()}
    assert "search" in slugs
    assert len(slugs) <= 6  # ADR 0015/0023 top-level router cap


def test_lazy_build_then_search_returns_canonical_hit(tmp_path: Path) -> None:
    app = build_app("t", vault_root=_vault(tmp_path), config_root=tmp_path / "cfg", pack="k")
    router = _search_tool(app).router
    res = asyncio.run(router.search(query="token bucket burst traffic"))
    assert res.items, "expected hits from lazy-built index"
    top = res.items[0]
    assert top.file.endswith("README.md")
    assert top.node_uri == "kay://entity/project/7"


def test_reindex_makes_new_content_searchable(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    app = build_app("t", vault_root=vault, config_root=tmp_path / "cfg", pack="k")
    search_router = _search_tool(app).router
    # build the index once (lazy)
    asyncio.run(search_router.search(query="anything"))

    # add a new doc the index has not seen
    new = vault / "Projects" / "8-quasar-telemetry"
    new.mkdir(parents=True)
    (new / "README.md").write_text(
        "---\nkind: project\nid: 8\ntitle: Quasar Telemetry\n---\n# Quasar Telemetry\n"
        "Distributed tracing spans with the qzxw marker for correlation.\n",
        encoding="utf-8",
    )
    admin = next(t for t in app.tools() if t.router.slug == "admin" and t.name == "admin_reindex").router
    asyncio.run(admin.reindex())

    res = asyncio.run(search_router.search(query="qzxw distributed tracing spans"))
    assert any(h.file.endswith("8-quasar-telemetry/README.md") for h in res.items)


def _routers(app):
    search_router = _search_tool(app).router
    entity_router = next(t for t in app.tools() if t.router.slug == "entity" and t.name == "entity_create").router
    return search_router, entity_router


def test_create_is_immediately_searchable_without_manual_reindex(tmp_path: Path) -> None:
    app = build_app("t", vault_root=_vault(tmp_path), config_root=tmp_path / "cfg", pack="k")
    search_router, entity = _routers(app)
    asyncio.run(search_router.search(query="warm the index"))  # lazy-build once

    asyncio.run(
        entity.create(
            type_="project",
            id_="11",
            slug="zephyr",
            frontmatter={"title": "Zephyr"},
            body="# Zephyr\nThe flonkulator subsystem coordinates blarnblock scheduling.\n",
        )
    )
    res = asyncio.run(search_router.search(query="flonkulator blarnblock scheduling"))
    assert any("11-zephyr" in h.file for h in res.items)


def test_delete_removes_from_search(tmp_path: Path) -> None:
    app = build_app("t", vault_root=_vault(tmp_path), config_root=tmp_path / "cfg", pack="k")
    search_router, entity = _routers(app)
    asyncio.run(
        entity.create(
            type_="project",
            id_="12",
            slug="gone",
            frontmatter={"title": "Gone"},
            body="# Gone\nThe quizzaxis marker should disappear after delete.\n",
        )
    )
    before = asyncio.run(search_router.search(query="quizzaxis marker")).items
    assert any(h.file.endswith("12-gone/README.md") for h in before)
    asyncio.run(entity.delete(type_="project", id_="12", force=True))
    after = asyncio.run(search_router.search(query="quizzaxis marker")).items
    # the deleted entity's own file (README) is gone from search (its orphaned
    # timeline companion may linger — that is a2kay's delete semantics, not search's).
    assert not any(h.file.endswith("12-gone/README.md") for h in after)
