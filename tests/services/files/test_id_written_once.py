"""The id is written once (ADR 0036): in the name when the pattern has an `{id}` slot,
otherwise in frontmatter."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core import frontmatter_io
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _router(tmp_path: Path) -> tuple[EntityRouter, Path]:
    v = build_vault(tmp_path, pack="k")
    validation = ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph)
    router = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    return router, v.layout.vault_root


def test_a_numbered_folder_holds_the_id_and_frontmatter_does_not(tmp_path: Path) -> None:
    router, vault = _router(tmp_path)
    result = run(router.create(type_="project", id_="85", slug="acme", frontmatter={"title": "Acme"}))
    assert result.path == "Projects/085-acme/README.md"
    assert result.uri == "kay://entity/project/85"
    fm = frontmatter_io.read(vault / result.path).frontmatter
    assert "id" not in fm
    assert fm["type"] == "project"


def test_a_template_id_line_is_dropped_for_a_numbered_kind(tmp_path: Path) -> None:
    # The K company template carries `id: "{{ id }}"`; the name already holds it.
    router, vault = _router(tmp_path)
    result = run(router.create(type_="company", id_="7", slug="fabrikam", frontmatter={"title": "Fabrikam"}))
    assert result.path == "Companies/007-fabrikam/README.md"
    assert "id" not in frontmatter_io.read(vault / result.path).frontmatter


def test_a_slug_named_kind_keeps_its_id_in_frontmatter(tmp_path: Path) -> None:
    router, vault = _router(tmp_path)
    result = run(router.create(type_="note", slug="pricing-ideas", frontmatter={"title": "Pricing"}))
    assert frontmatter_io.read(vault / result.path).frontmatter["id"] == "pricing-ideas"


def test_a_numbered_entity_reads_back_with_its_id(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    run(router.create(type_="project", id_="85", slug="acme", frontmatter={"title": "Acme"}))
    padded = run(router.read(type_="project", id_="085"))
    assert (padded.id, padded.uri) == ("85", "kay://entity/project/85")


def test_a_template_body_still_renders_the_id(tmp_path: Path) -> None:
    router, vault = _router(tmp_path)
    templates = vault / ".a2kay" / "templates"
    (templates / "project.md").write_text('---\nid: "{{ id }}"\ntitle: "{{ title }}"\n---\n# P{{ id }} — {{ title }}\n')
    result = run(router.create(type_="project", id_="85", slug="acme", frontmatter={"title": "Acme"}))
    doc = frontmatter_io.read(vault / result.path)
    assert "id" not in doc.frontmatter
    assert doc.body.startswith("# P85 — Acme")


def test_a_word_id_for_a_numbered_kind_is_not_found_on_read(tmp_path: Path) -> None:
    from a2kay.core.typed_errors import NotFoundError  # noqa: PLC0415

    router, _ = _router(tmp_path)
    with pytest.raises(NotFoundError):
        run(router.read(type_="project", id_="nope"))


def test_a_word_id_for_a_numbered_kind_is_refused_on_create(tmp_path: Path) -> None:
    from a2kay.core.typed_errors import ValidationError  # noqa: PLC0415

    router, vault = _router(tmp_path)
    with pytest.raises(ValidationError) as exc:
        run(router.create(type_="project", id_="c1", slug="x", frontmatter={"title": "X"}))
    assert exc.value.details["reason"] == "placement_arg_invalid"
    assert not (vault / "Projects").exists() or not any((vault / "Projects").iterdir())
