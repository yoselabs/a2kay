from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import install_bootstrap, plugin_kinds
from a2kay.core.vault import constitution
from a2kay.core.vault.layout import CONSTITUTION_STUB, VaultLayout
from a2kay.services.ontology_store import OntologyStore
from tests._vault import install_plugin

if TYPE_CHECKING:
    from pathlib import Path

_KINDS = [*plugin_kinds("kernel"), "ask", "profile"]


def _layout(tmp_path: Path, instance: str = "kay-test") -> VaultLayout:
    return VaultLayout.resolve(instance, tmp_path / "vault", tmp_path / "config")


def _install(tmp_path: Path, instance: str = "kay-test") -> Path:
    layout = _layout(tmp_path, instance)
    install_bootstrap(layout)
    return layout.ontology_dir


def _store(target: Path) -> OntologyStore:
    store = OntologyStore(dir_=target)
    store.load()
    return store


def test_install_creates_all_type_yaml_files(tmp_path: Path) -> None:
    target = _install(tmp_path)
    for type_ in _KINDS:
        assert (target / f"{type_}.yml").exists(), f"missing: {type_}.yml"


def test_bootstrap_installs_into_vault_dot_a2kay(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    assert (layout.vault_root / ".a2kay" / "ontology" / "project.yml").exists()
    assert not (layout.config_root / "a2kay").exists()


def test_fresh_install_loads_into_ontology_store(tmp_path: Path) -> None:
    target = _install(tmp_path)
    store = _store(target)
    assert sorted(store.names()) == sorted(_KINDS)


def test_kernel_ships_the_v2_kind_set_plus_org(tmp_path: Path) -> None:
    target = _install(tmp_path)
    names = set(_store(target).names())
    v2 = {
        "project",
        "research",
        "decision",
        "assessment",
        "option",
        "question",
        "experiment",
        "observation",
        "doc",
        "inbox",
        "person",
        "profile",
    }
    assert v2 <= names
    assert "org" in names


def test_no_shipped_kind_emits_a_companion(tmp_path: Path) -> None:
    store = _store(_install(tmp_path))
    for schema in store.schemas.values():
        assert schema.companion_kinds() == [], schema.name


def test_person_and_profile_label_field_is_title(tmp_path: Path) -> None:
    store = _store(_install(tmp_path))
    for type_ in ("person", "profile"):
        names = {f.name for f in store.get(type_).fields}
        assert "title" in names, f"{type_} must declare a `title` field"
        assert "display_name" not in names, f"{type_} must not declare `display_name`"


def test_profile_is_a_singleton(tmp_path: Path) -> None:
    store = _store(_install(tmp_path))
    assert store.get("profile").cardinality_per_instance == 1


def test_decision_is_numbered_per_project_and_padded_in_its_name(tmp_path: Path) -> None:
    decision = _store(_install(tmp_path)).get("decision")
    assert "{id:04}" in decision.file_pattern
    assert decision.id.type == "number"
    assert decision.handle is not None
    assert decision.handle.format == "ADR {n:04}"


def test_a_plugin_layered_over_the_kernel_overrides_its_kinds_file_pattern(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_plugin(layout, plugin="numbered")
    store = _store(layout.ontology_dir)
    assert store.get("research").file_pattern == "Researches/{id:03}-{slug}/readme.md"
    assert store.get("project").file_pattern == "Projects/{id:03}-{slug}/README.md"


_EXPECTED_SHAPES = {
    "decision": "leaf",
    "doc": "leaf",
    "assessment": "leaf",
    "option": "leaf",
    "question": "leaf",
    "experiment": "leaf",
    "observation": "leaf",
    "inbox": "leaf",
    "journal": "leaf",
    "person": "container",
    "profile": "leaf",
    "project": "container",
    "research": "container",
    "list": "container",
    "org": "container",
    "source": "leaf",
}


def test_every_type_declares_expected_shape(tmp_path: Path) -> None:
    store = _store(_install(tmp_path))
    for type_, expected in _EXPECTED_SHAPES.items():
        schema = store.get(type_)
        assert schema.shape == expected, f"{type_}: shape={schema.shape!r}, expected {expected!r}"


def test_ontology_raises_no_shape_mismatch(tmp_path: Path) -> None:
    from a2kay.services.validation import check_shape_mismatch  # noqa: PLC0415

    store = _store(_install(tmp_path))
    for schema in store.schemas.values():
        assert check_shape_mismatch(schema) == [], f"{schema.name} mismatch"


def test_idempotent_install_skips_existing(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    first = install_bootstrap(layout)
    assert first["copied"]
    assert first["skipped"] == []
    assert not [rel for rel in first["copied"] if rel.startswith("templates/")], "a kind has no template"
    second = install_bootstrap(layout)
    assert second["copied"] == []
    assert sorted(second["skipped"]) == sorted(first["copied"])


def test_bootstrap_writes_the_owners_constitution_stub_and_copies_no_kernel_rule(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    result = install_bootstrap(layout)
    assert "constitution.md" in result["copied"]
    assert layout.constitution_path.read_text(encoding="utf-8") == CONSTITUTION_STUB
    assert constitution.read(layout.constitution_path).is_empty
    shipped = constitution.plugin_rules(["kernel"])
    assert set(shipped.sections) == {
        "strength",
        "evidence",
        "doc_type",
        "source_type",
        "absorbed_into",
        "nature",
        "trust",
        "medium",
        "origin",
    }
    assert "felt < asserted < reported < documented < measured" in shipped.sections["strength"]
    assert (shipped.global_body or "").startswith("An observation is dated and attributed")


@pytest.mark.parametrize("force", [False, True])
def test_a_reinstall_never_replaces_the_owners_constitution(tmp_path: Path, force: bool) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    layout.constitution_path.write_text("## global\n\nmy accrued rule\n", encoding="utf-8")
    again = install_bootstrap(layout, force=force)
    assert "constitution.md" in again["skipped"]
    assert "my accrued rule" in layout.constitution_path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("edit", "force", "expected"),
    [
        pytest.param(
            "name: project\nid: {type: number}\nfile_pattern: Initiatives/{id}-{slug}/README.md\nshape: container\n",
            False,
            "Initiatives",
            id="user_override_persists_across_reinstall",
        ),
        pytest.param(
            "name: project\nid: {type: slug}\nfile_pattern: BAD\nshape: leaf\n",
            True,
            "Projects/{slug}/README.md",
            id="force_install_overwrites",
        ),
    ],
)
def test_a_reinstall_over_an_edited_type_yaml(tmp_path: Path, edit: str, force: bool, expected: str) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    yml = layout.ontology_dir / "project.yml"
    yml.write_text(edit, encoding="utf-8")
    install_bootstrap(layout, force=force)
    assert expected in yml.read_text(encoding="utf-8")


def test_install_copies_no_job_into_the_vault(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    install_bootstrap(_layout(tmp_path / "again"), plugin="none")

    assert list(layout.jobs_dir.glob("*.py")) == []
    assert (layout.ontology_dir / "project.yml").exists()
