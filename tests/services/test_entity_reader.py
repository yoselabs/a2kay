"""Shared entity reader (a2kay-mcp-resources).

`resolve_entity_path` is the one path-resolution unit shared by `entity.read`
and the `kay://entity/{type}/{id}` MCP resource, so the verb and the resource
cannot diverge. `read_entity_markdown` returns the entity's canonical on-disk
markdown verbatim.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import NotFoundError, UnknownTypeError
from a2kay.services.files.placement import read_entity_markdown, resolve_entity_path
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _components(tmp_path: Path):
    return init_and_build("reader-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def test_resolve_and_read_returns_canonical_markdown(tmp_path: Path) -> None:
    c = _components(tmp_path)
    asyncio.run(c.entity_router.create(type_="note", id_="alpha", slug="alpha", frontmatter={"title": "Alpha"}, body="hello body"))

    path = resolve_entity_path(c.layout.vault_root, c.ontology.schemas, c.graph, "note", "alpha")
    assert path.exists()
    markdown = read_entity_markdown(c.layout.vault_root, c.ontology.schemas, c.graph, "note", "alpha")
    # Byte-for-byte the file on disk.
    assert markdown == path.read_text(encoding="utf-8")
    assert "hello body" in markdown
    assert "type: note" in markdown


def test_missing_id_raises_not_found(tmp_path: Path) -> None:
    c = _components(tmp_path)
    with pytest.raises(NotFoundError):
        read_entity_markdown(c.layout.vault_root, c.ontology.schemas, c.graph, "note", "ghost")


def test_unknown_type_raises_unknown_type(tmp_path: Path) -> None:
    c = _components(tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        read_entity_markdown(c.layout.vault_root, c.ontology.schemas, c.graph, "no_such_type", "x")
    assert exc.value.details["reason"] == "unknown_type"
