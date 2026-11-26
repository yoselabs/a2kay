from __future__ import annotations

import asyncio
import inspect
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import OntologyInvalidError
from a2kay.routers._base import VERB_MARKER_ATTR
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import Entity, ValidationService
from tests._helpers import run
from tests._vault import init_and_build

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
        "id": {"type": "number"},
        "shape": "container",
        "when_to_use": "Track a delivery with a lifecycle and decisions.",
        "fields": [{"name": "code", "type": "string", "required": True}],
        "on_create_emit": ["timeline"],
    }


def test_register_and_describe_roundtrip(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    described = asyncio.run(router.describe(type_="project"))
    assert described.name == "project"
    assert described.file_pattern == "Projects/{id}-{slug}/README.md"
    assert described.on_create_emit == ["timeline"]


@pytest.mark.parametrize(
    ("definition", "attribute", "expected"),
    [
        pytest.param(
            {
                "name": "note",
                "file_pattern": "Notes/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "Jot a standalone note.",
            },
            "shape",
            "leaf",
            id="declared_shape",
        ),
        # Writing advice lives on the kind and reaches an agent through describe.
        pytest.param(
            {**_project_schema_dict(), "guidance": "Body sections: What, Why."},
            "guidance",
            "Body sections: What, Why.",
            id="the_kinds_guidance",
        ),
        # A kind that may sit at the root says where (ontology-v2 D9).
        pytest.param(
            {
                "name": "diary",
                "root_pattern": "Diary/{slug}.md",
                "file_pattern": "{parent_path}/diary/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "One day's notes.",
            },
            "root_pattern",
            "Diary/{slug}.md",
            id="the_root_pattern",
        ),
        pytest.param(
            {
                "name": "assessment",
                "file_pattern": "Assessments/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "x",
                "fields": [{"name": "status", "type": "string"}, {"name": "reason", "type": "string"}],
                "conditions": [{"when": {"status": "retired"}, "require": ["reason"]}],
            },
            "conditions",
            [{"when": {"status": "retired"}, "require": ["reason"]}],
            id="the_conditions",
        ),
    ],
)
def test_describe_surfaces_a_declared_attribute(tmp_path: Path, definition: dict, attribute: str, expected: object) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=definition))
    described = asyncio.run(router.describe(type_=definition["name"]))
    assert getattr(described, attribute) == expected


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
        "name": "org",
        "file_pattern": "Orgs/{id}-{slug}/README.md",
        "id": {"type": "number"},
        "shape": "container",
        "when_to_use": "Track an organization.",
        "fields": [{"name": "code", "type": "string", "required": True}, {"name": "statements", "type": "string"}],
    }


def test_describe_surfaces_type_scoped_constitution(tmp_path: Path) -> None:
    router, _s, _v = _build_with_vault(tmp_path)
    _write_constitution(tmp_path, "## global\n\nEarn structure.\n\n## statements\n\n- Confidence never becomes basis.\n")
    asyncio.run(router.register(definition=_kind_with_statements_field()))
    described = asyncio.run(router.describe(type_="org"))
    assert "Earn structure." in (described.constitution or "")
    assert "Confidence never becomes basis." in (described.constitution or "")


def test_describe_omits_non_matching_constitution(tmp_path: Path) -> None:
    router, _s, _v = _build_with_vault(tmp_path)
    _write_constitution(tmp_path, "## global\n\nEarn structure.\n\n## statements\n\n- statement rule.\n")
    # `note` declares no `statements` field.
    asyncio.run(
        router.register(
            definition={
                "name": "note",
                "file_pattern": "Notes/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "Jot.",
            }
        )
    )
    described = asyncio.run(router.describe(type_="note"))
    assert "Earn structure." in (described.constitution or "")  # global always surfaces
    assert "statement rule." not in (described.constitution or "")


def test_describe_absent_constitution_is_none(tmp_path: Path) -> None:
    router, _s, _v = _build_with_vault(tmp_path)
    asyncio.run(router.register(definition=_kind_with_statements_field()))
    described = asyncio.run(router.describe(type_="org"))
    assert not described.constitution


def test_register_syncs_with_validation_service(tmp_path: Path) -> None:
    router, _store, validation = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    # validate against the kind we just registered
    result = validation.validate_entity(Entity(type="project", id="1", fields={"code": "p1"}, body=""))
    assert result.is_ok or result.severity == "warn"
    assert validation.schema_for("project") is not None


def test_list_types_returns_registered(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    listed = asyncio.run(router.list_types())
    assert len(listed) == 1
    assert listed[0].name == "project"
    # The shape says whether entities of the kind can hold others, which the owner's web UI needs to offer a tree (ADR 0078).
    assert listed[0].shape == "container"


@pytest.mark.parametrize(
    ("first", "clash"),
    [
        pytest.param(
            _project_schema_dict(),
            {
                "name": "initiative",
                "file_pattern": "Projects/{id}-{slug}/README.md",
                "id": {"type": "number"},
                "shape": "container",
                "when_to_use": "x",
            },
            id="file_pattern",
        ),
        pytest.param(
            {"name": "a", "file_pattern": "Diary/{slug}.md", "id": {"type": "slug"}, "shape": "leaf", "when_to_use": "x"},
            {
                "name": "b",
                "root_pattern": "Diary/{slug}.md",
                "file_pattern": "{parent_path}/b/{slug}.md",
                "id": {"type": "slug"},
                "shape": "leaf",
                "when_to_use": "y",
            },
            id="root_pattern",
        ),
    ],
)
def test_register_collision_raises(tmp_path: Path, first: dict, clash: dict) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=first))
    with pytest.raises(OntologyInvalidError):
        asyncio.run(router.register(definition=clash))


def test_register_without_when_to_use_rejected(tmp_path: Path) -> None:
    """ontology-engine (lean-ontology): a type missing `when_to_use` fails register."""
    from a2kay.core.typed_errors import A2KayError  # noqa: PLC0415

    router, store, _v = _build(tmp_path)
    with pytest.raises(A2KayError) as exc:
        asyncio.run(router.register(definition={"name": "bad", "file_pattern": "Bad/{slug}.md", "id": {"type": "slug"}, "shape": "leaf"}))
    assert "when_to_use" in str(exc.value)
    # No config file was written.
    assert "bad" not in store.names()


def test_update_patches_existing(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    asyncio.run(router.register(definition=_project_schema_dict()))
    asyncio.run(router.update(type_="project", patch={"file_pattern": "Initiatives/{id}-{slug}/README.md", "shape": "container"}))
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


def test_the_admission_ladder_is_taught_where_a_kind_is_added_not_in_every_agents_first_screen() -> None:
    """Adding a kind is the owner's act at a terminal (ADR 0068): its help carries the ladder and the three gates."""
    doc = inspect.getdoc(OntologyRouter.register) or ""
    for taught in (
        "admission ladder",
        "lowest rung that holds it",
        "A kind must pass three gates",
        "differs from its nearest kind by what it is",
    ):
        assert taught in doc, taught
    assert "admission ladder" in (inspect.getdoc(OntologyRouter.update) or "")


# --- ontology_ui: the whole ontology as the web UI needs it (ADR 0082) ---------------------------------------------------


def _ui(tmp_path: Path) -> dict[str, dict]:
    """The kernel kinds as the UI model gives them, by name."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    model = run(c.ontology_router.ui()).model_dump(mode="json", exclude_none=True)
    return {k["name"]: k for k in model["kinds"]}


def test_a_link_field_says_which_kinds_it_points_to(tmp_path: Path) -> None:
    kinds = _ui(tmp_path)
    people = next(f for f in kinds["conversation"]["fields"] if f["name"] == "people")
    assert (people["type"], people["many"], people["link_to"]) == ("link", True, ["person"])


def test_a_kind_lists_the_fields_of_other_kinds_that_link_to_it(tmp_path: Path) -> None:
    kinds = _ui(tmp_path)
    assert {"kind": "conversation", "field": "people"} in kinds["person"]["incoming"]
    assert {"kind": "task", "field": "sources"} in kinds["conversation"]["incoming"]
    assert {"kind": "action_item", "field": "conversation"} in kinds["conversation"]["incoming"], "an inline kind links too"


def test_a_kind_carries_its_time_summary_shape_and_status_classes(tmp_path: Path) -> None:
    kinds = _ui(tmp_path)
    assert kinds["conversation"]["time"] == ["started_at"]
    assert kinds["conversation"]["shape"] == "leaf"
    assert kinds["project"]["shape"] == "container"
    assert kinds["action_item"]["storage"] == "inline"
    assert kinds["conversation"]["storage"] == "file"
    status = next(f for f in kinds["action_item"]["fields"] if f["name"] == "status")
    assert status["enum"] == ["open", "done", "reviewed"]
    assert status["classes"] == {"live": ["open"], "done": ["done"]}


def test_a_container_names_the_kinds_it_may_hold(tmp_path: Path) -> None:
    kinds = _ui(tmp_path)
    assert "task" in kinds["project"]["children"]
    assert kinds["task"]["parents"] and "project" in kinds["task"]["parents"]


def test_the_ui_model_is_a_read_on_the_api_and_never_on_mcp(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    marker = getattr(router.ui, VERB_MARKER_ATTR)
    assert "mcp" not in marker.expose
    assert "api" in marker.expose
    assert marker.hints.read_only


def test_the_ui_model_carries_the_hints_a_kind_declares(tmp_path: Path) -> None:
    kinds = _ui(tmp_path)
    assert kinds["action_item"]["ui"]["queue"] == {"status": "status", "waiting": "live", "owner": "owed_by", "due": "due"}
    assert kinds["task"]["ui"]["queue"] == {"status": "status", "waiting": "live", "owner": "owed_by", "due": "due"}, (
        "a live task, the proposed ones among them, waits for the owner"
    )
    assert kinds["conversation"]["ui"]["together"] == [["started_at", "ended_at", "duration_sec"]]
    duration = next(f for f in kinds["conversation"]["fields"] if f["name"] == "duration_sec")
    assert duration["format"] == "duration"
    assert "ui" not in kinds["person"], "a kind with no hints says none"


def test_an_inline_kind_says_when_its_items_happened(tmp_path: Path) -> None:
    kinds = _ui(tmp_path)
    assert kinds["action_item"]["time"] == ["started_at"], "the calendar places an action item on the day of its call"
    assert kinds["conversation"]["time"] == ["started_at"]


def test_a_registered_kind_keeps_its_ui_hints_through_describe(tmp_path: Path) -> None:
    router, _store, _v = _build(tmp_path)
    definition = {**_project_schema_dict(), "ui": {"hide": ["code"]}}
    asyncio.run(router.register(definition=definition))
    assert asyncio.run(router.describe(type_="project")).ui == {"hide": ["code"]}
