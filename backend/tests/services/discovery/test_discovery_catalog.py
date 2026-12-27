"""Single-page ordering rules for the deterministic discovery catalog."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from ruamel.yaml import YAML

from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.sensitivity import FULL, NORMAL
from a2kay.core.typed_errors import CursorMismatchError, InvalidArgumentError
from a2kay.services.discovery import catalog as discovery_catalog
from a2kay.services.discovery.catalog import DiscoveryCatalog
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("names", [("alpha", "alpha-more"), ("item1", "item10")])
def test_prefix_names_remain_reachable_across_pages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, names: tuple[str, str]) -> None:
    c = init_and_build("kay-demo", tmp_path / "vault", tmp_path / "config")
    for name in names:
        schema = EntityType(name=name, id=IdSpec(type="slug"), shape="leaf", group=name, file_pattern=f"Catalog/{name}/{{id}}.md")
        (c.layout.ontology_dir / f"{name}.yml").write_text(schema.model_dump_json())
    c.ontology.load()
    monkeypatch.setattr(discovery_catalog, "PAGE_ROWS", 1)
    catalog = DiscoveryCatalog(c.ontology, c.layout)
    cursor = None
    seen: list[str] = []
    for _ in range(100):
        page = catalog.page(plugin="owner", group=None, purpose="read", cursor=cursor, visibility=FULL)
        seen.extend(card.name for card in page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert set(names) <= set(seen)
    assert len(seen) == len(set(seen))


@pytest.mark.parametrize("group", [None, "empty"])
def test_oversized_guidance_never_escapes_the_page_budget(tmp_path: Path, group: str | None) -> None:
    c = init_and_build("kay-demo", tmp_path / "vault", tmp_path / "config")
    marker = YAML(typ="safe").load(c.layout.plugin_marker.read_text())
    marker["installed"].append("fictional")
    marker["catalog"] = {"fictional": {"guidance": "Fictional rule. " * 500, "groups": {"empty": "No kinds."}}}
    c.layout.plugin_marker.write_text(json.dumps(marker))
    c.ontology.load()
    catalog = DiscoveryCatalog(c.ontology, c.layout)
    with pytest.raises(InvalidArgumentError):
        catalog.page(plugin="fictional", group=group, purpose="write", cursor=None, visibility=FULL)


def test_cursor_scope_includes_visibility_and_has_a_supported_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = init_and_build("kay-demo", tmp_path / "vault", tmp_path / "config")
    monkeypatch.setattr(discovery_catalog, "PAGE_ROWS", 1)
    catalog = DiscoveryCatalog(c.ontology, c.layout)
    first = catalog.page(plugin=None, group=None, purpose="read", cursor=None, visibility=FULL)
    assert first.next_cursor
    with pytest.raises(CursorMismatchError) as refused:
        catalog.page(plugin=None, group=None, purpose="read", cursor=first.next_cursor, visibility=NORMAL)
    assert refused.value.details["restart"] == {"tool": "intro", "args": {"view": "overview"}}
