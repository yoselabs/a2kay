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


def test_validation_service_is_provided_as_singleton(tmp_path: Path) -> None:
    """Spec: EntityRouter and GraphRouter MUST receive the same instance.

    a2kit's Container.get is async and SINGLETON-by-default, so two resolutions
    from the root container return the same object identity. Once the routers
    land in groups 10/14 they'll share this instance via constructor injection.
    """
    app = _build(tmp_path)

    async def _resolve_twice() -> tuple[ValidationService, ValidationService]:
        c = app.container()
        first = await c.get(ValidationService)
        second = await c.get(ValidationService)
        return first, second

    first, second = asyncio.run(_resolve_twice())
    assert first is second
    assert isinstance(first, ValidationService)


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

    # internal_uds=None → the job-trigger service returns immediately (inert).
    asyncio.run(services[0](SimpleNamespace(internal_uds=None, transport="http")))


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
