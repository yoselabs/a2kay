"""Core kinds (ADR 0037): what the engine names, it ships — on every vault, undeletable."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.files.placement import profile_kernel_path
from a2kay.services.ontology_store import CORE_KINDS, OntologyStore
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("pack", ["none", "kernel", "k"])
def test_every_vault_has_a_profile_kind_whatever_its_pack(tmp_path: Path, pack: str) -> None:
    v = build_vault(tmp_path, pack=pack)
    assert "profile" in CORE_KINDS
    assert "profile" in v.ontology.schemas
    assert profile_kernel_path(v.ontology.schemas) == "Profile/me.md"


def test_a_core_kind_survives_its_file_being_deleted(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    (v.layout.ontology_dir / "profile.yml").unlink(missing_ok=True)
    reloaded = OntologyStore(dir_=v.layout.ontology_dir, vault=v.layout.vault_root)
    reloaded.load()
    assert "profile" in reloaded.schemas


def test_a_core_kind_cannot_be_deleted(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    router = OntologyRouter(v.ontology, ValidationService(schemas=v.ontology.schemas))
    with pytest.raises(ValidationError) as exc:
        run(router.delete_type(type_="profile"))
    assert exc.value.details["reason"] == "core_kind"
    assert "profile" in v.ontology.schemas


def test_a_vault_override_of_a_core_kind_wins(tmp_path: Path) -> None:
    v = build_vault(tmp_path, pack="none")
    (v.layout.ontology_dir / "profile.yml").write_text(
        "name: profile\nfile_pattern: Identity/me.md\nwhen_to_use: Who I am.\nshape: leaf\n",
        encoding="utf-8",
    )
    v.ontology.load()
    assert profile_kernel_path(v.ontology.schemas) == "Identity/me.md"


def test_a_vault_without_the_template_still_gets_the_kernel_body(tmp_path: Path) -> None:
    v = build_vault(tmp_path, pack="none")
    (v.layout.vault_root / ".a2kay" / "templates" / "profile.md").unlink(missing_ok=True)
    validation = ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    made = run(entity.create(type_="profile", id_="me", frontmatter={"title": "Robin Vale"}))
    assert made.path == "Profile/me.md"
    assert "identity KERNEL" in (v.layout.vault_root / made.path).read_text(encoding="utf-8")
