"""Meta-schema enforced on register/update (block) and load (finding) — Change 2, group 5."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import OntologyInvalidError
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _router(tmp_path: Path) -> tuple[OntologyRouter, OntologyStore]:
    store = OntologyStore(dir_=tmp_path / "ontology", vault=tmp_path)
    store.load()
    return OntologyRouter(store=store, validation=ValidationService(schemas=store)), store


@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        (
            {
                "name": "widget",
                "file_pattern": "Widgets/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "fields": [{"name": "x", "type": "flurb"}],
            },
            "malformed_schema",
        ),
        (
            {
                "name": "widget",
                "file_pattern": "Widgets/{slug}.md",
                "id": {"type": "slug"},
                "when_to_use": "Reach for a widget.",
            },
            "shape",
        ),
    ],
    ids=["malformed_kind", "file_kind_without_shape"],
)
def test_register_rejects_malformed_kind(tmp_path: Path, definition: dict[str, object], expected: str) -> None:
    router, _store = _router(tmp_path)
    with pytest.raises(OntologyInvalidError) as exc:
        asyncio.run(router.register(definition=definition))
    assert expected in str(exc.value)
    # No config file written.
    assert not (tmp_path / "ontology" / "widget.yml").exists()


def test_register_accepts_wellformed_kind(tmp_path: Path) -> None:
    router, _store = _router(tmp_path)
    good: dict[str, object] = {
        "name": "widget",
        "file_pattern": "Widgets/{slug}.md",
        "id": {"type": "slug"},
        "shape": "leaf",
        "when_to_use": "Reach for a widget when you need a widget.",
        "fields": [{"name": "status", "type": "string", "enum": ["a", "b"]}],
    }
    result = asyncio.run(router.register(definition=good))
    assert result.name == "widget"


def test_load_surfaces_malformed_vault_kind_as_finding(tmp_path: Path) -> None:
    ont = tmp_path / "ontology"
    ont.mkdir(parents=True)
    (ont / "widget.yml").write_text(
        "name: widget\nid: {type: slug}\nfile_pattern: Widgets/{slug}.md\nshape: leaf\nfields:\n  - name: x\n    type: flurb\n",
        encoding="utf-8",
    )
    store = OntologyStore(dir_=ont, vault=tmp_path)
    store.load()
    findings = store.load_findings()
    assert findings
    assert any("widget" in f for f in findings)
    # Still loaded best-effort (not silently dropped, not crashed).
    assert "widget" in store.names()


def test_load_reports_a_file_kind_without_shape_and_does_not_place_it(tmp_path: Path) -> None:
    ont = tmp_path / "ontology"
    ont.mkdir(parents=True)
    (ont / "widget.yml").write_text(
        "name: widget\nid: {type: slug}\nfile_pattern: Widgets/{slug}.md\nwhen_to_use: A widget.\n", encoding="utf-8"
    )
    store = OntologyStore(dir_=ont, vault=tmp_path)
    store.load()
    assert any("widget" in f and "shape" in f for f in store.load_findings())
    assert "widget" not in store.names()
