"""Single-page ordering rules for the deterministic discovery catalog."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.sensitivity import FULL
from a2kay.services import discovery_catalog
from a2kay.services.discovery_catalog import DiscoveryCatalog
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
