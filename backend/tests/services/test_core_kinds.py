"""Core kinds (ADR 0037): what the engine names, it ships — on every vault, undeletable."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError
from a2kay.routers.ontology import OntologyRouter
from a2kay.services.files.placement import profile_kernel_path
from a2kay.services.ontology_store import CORE_KINDS, OntologyStore
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("plugin", ["none", "kernel", "numbered"])
def test_every_vault_has_a_profile_kind_whatever_its_plugin(tmp_path: Path, plugin: str) -> None:
    v = build_vault(tmp_path, plugin=plugin)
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
    router = OntologyRouter(v.ontology, ValidationService(schemas=v.ontology))
    with pytest.raises(A2KayError) as exc:
        run(router.delete_type(type_="profile"))
    assert exc.value.code == "ontology_invalid"
    assert "profile" in v.ontology.schemas


def test_a_vault_override_of_a_core_kind_wins(tmp_path: Path) -> None:
    v = build_vault(tmp_path, plugin="none")
    (v.layout.ontology_dir / "profile.yml").write_text(
        "name: profile\nid: {type: given}\nfile_pattern: Identity/me.md\nwhen_to_use: Who I am.\nshape: leaf\n",
        encoding="utf-8",
    )
    v.ontology.load()
    assert profile_kernel_path(v.ontology.schemas) == "Identity/me.md"
