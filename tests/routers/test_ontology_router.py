from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType
from a2kay.core.typed_errors import FilePatternCollisionError, UnknownTypeError
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import Entity, ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _build(tmp_path: Path) -> tuple[OntologyRouter, OntologyStore, ValidationService]:
    store = OntologyStore(dir_=tmp_path)
    validation = ValidationService(schemas=store)
    return OntologyRouter(store=store, validation=validation), store, validation


def _project_schema_dict() -> dict:
    return {
        "name": "project",
        "file_pattern": "Projects/{id}-{slug}/README.md",
        "when_to_use": "Track a delivery with a lifecycle and decisions.",
        "fields": [{"name": "code", "type": "string", "required": True}],
        "children": {"timeline": "1"},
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


def _build_with_vault(tmp_path: Path) -> tuple[OntologyRouter, OntologyStore, ValidationService]:
    store = OntologyStore(dir_=tmp_path / "ont", vault=tmp_path / "vault")
    validation = ValidationService(schemas=store)
    router = OntologyRouter(store=store, validation=validation, constitution_path=tmp_path / "vault" / ".a2kay" / "constitution.md")
    return router, store, validation


def _write_constitution(tmp_path: Path, text: str) -> None:
    p = tmp_path / "vault" / ".a2kay" / "constitution.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _kind_with_statements_field() -> dict:
    return {
        "name": "company",
        "file_pattern": "Companies/{id}-{slug}/README.md",
        "when_to_use": "Track an organization.",
        "fields": [{"name": "code", "type": "string", "required": True}, {"name": "statements", "type": "string"}],
    }


def test_describe_surfaces_type_scoped_constitution(tmp_path: Path) -> None:
    router, _s, _v = _build_with_vault(tmp_path)
    _write_constitution(tmp_path, "## global\n\nEarn structure.\n\n## statements\n\n- Confidence never becomes basis.\n")
    asyncio.run(router.register(definition=_kind_with_statements_field()))
    described = asyncio.run(router.describe(type_="company"))
    assert "Earn structure." in (described.constitution or "")
    assert "Confidence never becomes basis." in (described.constitution or "")


def test_describe_omits_non_matching_constitution(tmp_path: Path) -> None:
    router, _s, _v = _build_with_vault(tmp_path)
    _write_constitution(tmp_path, "## global\n\nEarn structure.\n\n## statements\n\n- statement rule.\n")
    # `note` declares no `statements` field.
    asyncio.run(router.register(definition={"name": "note", "file_pattern": "Notes/{slug}.md", "when_to_use": "Jot."}))
    described = asyncio.run(router.describe(type_="note"))
    assert "Earn structure." in (described.constitution or "")  # global always surfaces
    assert "statement rule." not in (described.constitution or "")


def test_describe_absent_constitution_is_none(tmp_path: Path) -> None:
    router, _s, _v = _build_with_vault(tmp_path)
    asyncio.run(router.register(definition=_kind_with_statements_field()))
    described = asyncio.run(router.describe(type_="company"))
    assert not described.constitution


def test_register_syncs_with_validation_service(tmp_path: Path) -> None:
    router, _store, validation = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    # validate against the kind we just registered
    result = validation.validate_entity(Entity(type="project", id="p1", fields={"code": "p1"}, body=""))
    assert result.is_ok or result.severity == "warn"
    assert validation.schema_for("project") is not None


def test_list_types_returns_registered(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    listed = asyncio.run(router.list_types())
    assert len(listed) == 1
    assert listed[0].name == "project"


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
        router.validate_type(type_="project", frontmatter={"code": ["p1"]}, body=""),
    )
    assert out.severity == "warn"
    assert any(w.check == "type_coerce" for w in out.warnings)


def test_describe_unknown_raises(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        asyncio.run(router.describe(type_="nope"))
    assert exc.value.details["reason"] == "unknown_type"


def test_describe_returns_the_kinds_guidance(tmp_path: Path) -> None:
    """Writing advice lives on the kind and reaches an agent through describe."""
    router, _store, _v = _build(tmp_path)
    definition = {**_project_schema_dict(), "guidance": "Body sections: What, Why."}
    asyncio.run(router.register(definition=definition))
    assert asyncio.run(router.describe(type_="project")).guidance == "Body sections: What, Why."


def test_a_template_key_is_reported_and_ignored() -> None:
    from a2kay.core.meta_schema import validate_type_definition  # noqa: PLC0415

    raw = {"name": "note", "file_pattern": "Notes/{slug}.md", "when_to_use": "A note.", "template": "note.md"}
    assert any(r.startswith("template:replaced") for r in validate_type_definition(raw))
    assert "template" not in EntityType.model_validate(raw).model_dump()


def test_describe_names_the_root_pattern(tmp_path: Path) -> None:
    """A kind that may sit at the root says where (ontology-v2 D9)."""
    router, _store, _v = _build(tmp_path)
    definition = {
        "name": "diary",
        "root_pattern": "Diary/{slug}.md",
        "file_pattern": "{parent_path}/diary/{slug}.md",
        "when_to_use": "One day's notes.",
    }
    asyncio.run(router.register(definition=definition))
    assert asyncio.run(router.describe(type_="diary")).root_pattern == "Diary/{slug}.md"


def test_a_root_pattern_cannot_collide(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition={"name": "a", "file_pattern": "Diary/{slug}.md", "when_to_use": "x"}))
    clash = {"name": "b", "root_pattern": "Diary/{slug}.md", "file_pattern": "{parent_path}/b/{slug}.md", "when_to_use": "y"}
    with pytest.raises(FilePatternCollisionError):
        asyncio.run(router.register(definition=clash))


def test_describe_lists_the_conditions(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    definition = {
        "name": "claim",
        "file_pattern": "Claims/{slug}.md",
        "when_to_use": "x",
        "fields": [{"name": "status", "type": "string"}, {"name": "reason", "type": "string"}],
        "conditions": [{"when": {"status": "retired"}, "require": ["reason"]}],
    }
    asyncio.run(router.register(definition=definition))
    assert asyncio.run(router.describe(type_="claim")).conditions == [{"when": {"status": "retired"}, "require": ["reason"]}]
