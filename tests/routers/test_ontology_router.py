from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from a2kay.core.typed_errors import FilePatternCollisionError, UnknownTypeError
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService


def _build(tmp_path: Path) -> tuple[OntologyRouter, OntologyStore, ValidationService]:
    store = OntologyStore(dir_=tmp_path)
    validation = ValidationService()
    return OntologyRouter(store=store, validation=validation), store, validation


def _project_schema_dict() -> dict:
    return {
        "name": "project",
        "file_pattern": "Projects/{id}-{slug}/README.md",
        "when_to_use": "Track a delivery with a lifecycle and decisions.",
        "fields": [{"name": "id", "type": "string", "required": True}],
        "required_relations": [{"name": "timeline", "type": "timeline", "cardinality": "1"}],
        "on_create_emit": ["timeline"],
    }


def test_register_and_describe_roundtrip(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    described = asyncio.run(router.describe(type_="project"))
    assert described.name == "project"
    assert described.file_pattern == "Projects/{id}-{slug}/README.md"
    assert described.on_create_emit == ["timeline"]


def test_describe_surfaces_effective_shape(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    described = asyncio.run(router.describe(type_="project"))
    # No shape declared → container is inferred from the README.md pattern.
    assert described.shape == "container"


def test_describe_surfaces_declared_shape(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(
        router.register(
            definition={
                "name": "note",
                "file_pattern": "Notes/{slug}.md",
                "shape": "leaf",
                "when_to_use": "Jot a standalone note.",
            }
        )
    )
    described = asyncio.run(router.describe(type_="note"))
    assert described.shape == "leaf"


def test_describe_is_schema_derived_only(tmp_path: Path) -> None:
    """Spec: describe MUST be the schema; no separate description field exists."""
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    described = asyncio.run(router.describe(type_="project"))
    # describe IS the schema — the model has no free-text kind-level description field.
    assert not hasattr(described, "description")


def test_register_syncs_with_validation_service(tmp_path: Path) -> None:
    router, _store, validation = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    # validate against the kind we just registered
    result = validation.validate_entity("project", {"id": "p1", "timeline": "kay://entity/timeline/t1"}, body="")
    assert result.is_ok or result.severity == "warn"
    assert validation.schema_for("project") is not None


def test_list_types_returns_registered(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    listed = asyncio.run(router.list_types())
    assert len(listed) == 1
    assert listed[0]["name"] == "project"


def test_register_collision_raises(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    clone = {"name": "initiative", "file_pattern": "Projects/{id}-{slug}/README.md", "when_to_use": "x"}
    with pytest.raises(FilePatternCollisionError):
        asyncio.run(router.register(definition=clone))


def test_register_without_when_to_use_rejected(tmp_path: Path) -> None:
    """ontology-engine (lean-ontology): a type missing `when_to_use` fails register."""
    from a2kay.core.typed_errors import ValidationError  # noqa: PLC0415

    router, store, _v = _build(tmp_path)
    with pytest.raises(ValidationError) as exc:
        asyncio.run(router.register(definition={"name": "bad", "file_pattern": "Bad/{slug}.md"}))
    assert "when_to_use" in str(exc.value)
    # No config file was written.
    assert "bad" not in store.names()


def test_update_patches_existing(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    asyncio.run(router.update(type_="project", patch={"file_pattern": "Initiatives/{id}-{slug}/README.md"}))
    described = asyncio.run(router.describe(type_="project"))
    assert described.file_pattern == "Initiatives/{id}-{slug}/README.md"


def test_delete_type_drops_from_store_and_validation(tmp_path: Path) -> None:
    router, store, validation = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    asyncio.run(router.delete_type(type_="project"))
    assert "project" not in store.names()
    assert validation.schema_for("project") is None


def test_validate_type_returns_severity(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    out = asyncio.run(
        router.validate_type(type_="project", frontmatter={"id": "p1"}, body=""),
    )
    assert out.severity == "warn"
    assert any(w.check == "required_relation" for w in out.warnings)


def test_describe_unknown_raises(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        asyncio.run(router.describe(type_="nope"))
    assert exc.value.details["reason"] == "unknown_type"
