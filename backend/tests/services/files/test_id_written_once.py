"""The id is written once (ADR 0036): in the name when the pattern has an `{id}` slot,
otherwise in frontmatter."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.files import frontmatter_io
from tests._helpers import run

if TYPE_CHECKING:
    from tests.conftest import Vault


def test_a_numbered_folder_holds_the_id_and_frontmatter_does_not(vault: Vault) -> None:
    router, root = vault.entity_router(), vault.root
    result = run(router.create(type_="project", id_="85", title="Acme", body="Notes.\n"))
    assert result.ref == "project/85"
    fm = frontmatter_io.read(root / "Projects/085-acme/README.md").frontmatter
    assert "id" not in fm
    assert fm["type"] == "project"


def test_a_slug_named_kind_keeps_its_id_in_frontmatter(vault: Vault) -> None:
    router, root = vault.entity_router(), vault.root
    result = run(router.create(type_="note", id_="pricing-ideas", title="Pricing"))
    assert result.ref == "note/pricing-ideas"
    assert frontmatter_io.read(root / "Notes/pricing-ideas.md").frontmatter["id"] == "pricing-ideas"


def test_a_numbered_entity_reads_back_with_its_id(vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="85", title="Acme", body="Notes.\n"))
    padded = run(router.read(ref="project/085"))
    assert (padded.id, padded.ref) == ("85", "project/85")


def test_a_word_id_for_a_numbered_kind_is_not_found_on_read(vault: Vault) -> None:
    from a2kay.core.typed_errors import NotFoundError  # noqa: PLC0415

    router = vault.entity_router()
    with pytest.raises(NotFoundError):
        run(router.read(ref="project/nope"))


def test_a_word_id_for_a_numbered_kind_is_refused_on_create(vault: Vault) -> None:
    from a2kay.core.typed_errors import A2KayError  # noqa: PLC0415

    router, root = vault.entity_router(), vault.root
    with pytest.raises(A2KayError) as exc:
        run(router.create(type_="project", id_="c1", title="X", body="Notes.\n"))
    assert exc.value.code == "validation_failed"
    assert "invalid_id" in str(exc.value)
    assert not (root / "Projects").exists() or not any((root / "Projects").iterdir())
