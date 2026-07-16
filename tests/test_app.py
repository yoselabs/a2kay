from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import a2kit

from a2kay.app import app_from_components, build_app, build_components
from a2kay.services.validation import ValidationService


def _build(tmp_path: Path) -> a2kit.App:
    return build_app(instance="kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def test_build_app_returns_a2kit_app(tmp_path: Path) -> None:
    app = _build(tmp_path)
    assert isinstance(app, a2kit.App)


def test_build_app_scaffolds_vault(tmp_path: Path) -> None:
    """ADR 0014/0017: building an app makes the vault git-ready with `.a2kay/`."""
    _build(tmp_path)
    vault = tmp_path / "vault"
    assert (vault / ".a2kay" / "ontology" / "project.yml").exists()
    assert (vault / ".a2kay" / "prompt.md").exists()
    assert (vault / ".gitignore").exists()
    assert (vault / ".gitattributes").exists()


def test_validation_service_is_shared_across_routers(tmp_path: Path) -> None:
    """Spec: EntityRouter and GraphRouter MUST receive the same ValidationService.

    The instance is shared by **constructor injection** from the single composition
    root (`build_components`), not by an a2kit DI container — the App no longer
    declares `providers` (sunset Phase 3.3). This pins the real sharing invariant:
    both routers, and `Components.validation`, are the one identical object.
    """
    c = build_components("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    assert isinstance(c.validation, ValidationService)
    assert c.entity_router._validation is c.validation
    assert c.graph_router._validation is c.validation


def test_app_registers_the_on_serve_services(tmp_path: Path) -> None:
    """job-scheduler/change-events/fs-watcher: the App carries its serve_services (ADR-0030).

    a2kit's `serve` runs them inside the serve runtime; a CLI verb never does. Two
    are registered: the job-trigger service (inert without a spoke) and the
    fs-watcher. We prove the first is inert by driving it with a no-spoke
    ServeContext stand-in — it must return at once without firing anything.
    """
    components = build_components("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    app = app_from_components(components)

    services = type(app).serve_services
    assert len(services) == 2

    # internal_url=None → the job-trigger service returns immediately (inert).
    asyncio.run(services[0](SimpleNamespace(internal_url=None, transport="http")))


def test_entity_router_publishes_to_the_components_change_bus(tmp_path: Path) -> None:
    """change-events: build_components wires the EntityRouter to c.events.

    Proven behaviorally — a write through the wired router reaches a subscriber on
    the same `c.events` bus.
    """
    components = build_components("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    seen: list[str] = []
    components.events.subscribe(lambda e: seen.append(e.op))

    asyncio.run(components.entity_router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))

    assert seen == ["created"]
