"""Tests for the bootstrap ontology plugins and first-run installer.

Plugin model: the neutral ``kernel`` is the default (see tests/bootstrap/test_plugin_install.py
for the plugin mechanics). These tests assert the shipped kind definitions.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import BOOTSTRAP_JOB_NAMES, install_bootstrap, plugin_kinds
from a2kay.core import constitution
from a2kay.core.layout import VaultLayout
from a2kay.services.jobs.manifest import discover
from a2kay.services.jobs.trust import TrustStore
from a2kay.services.ontology_store import OntologyStore
from tests._vault import install_plugin

if TYPE_CHECKING:
    from pathlib import Path

_KINDS = [*plugin_kinds("kernel"), "ask", "profile"]  # the kernel's kinds + the core kinds (ADR 0037)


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
    """ADR 0014: bootstrap lands in the vault's `.a2kay/`, not the config home."""
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    assert (layout.vault_root / ".a2kay" / "ontology" / "project.yml").exists()
    # The config home is NOT used for the portable ontology.
    assert not (layout.config_root / "a2kay").exists()


def test_fresh_install_loads_into_ontology_store(tmp_path: Path) -> None:
    target = _install(tmp_path)
    store = _store(target)
    assert sorted(store.names()) == sorted(_KINDS)


def test_kernel_ships_the_v2_kind_set_plus_org(tmp_path: Path) -> None:
    """The kernel plugin carries the ontology-v2 kinds, `org` included."""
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
    """ontology-v2 dropped the project/research `timeline`: no kind requires a child
    exactly once, so a create writes only the entity asked for."""
    store = _store(_install(tmp_path))
    for schema in store.schemas.values():
        assert schema.companion_kinds() == [], schema.name


def test_person_and_profile_label_field_is_title(tmp_path: Path) -> None:
    """lean-ontology D-2: every type's single label field is `title`."""
    store = _store(_install(tmp_path))
    for type_ in ("person", "profile"):
        names = {f.name for f in store.get(type_).fields}
        assert "title" in names, f"{type_} must declare a `title` field"
        assert "display_name" not in names, f"{type_} must not declare `display_name`"


def test_profile_is_a_singleton(tmp_path: Path) -> None:
    """profile is a core kind: one per instance."""
    store = _store(_install(tmp_path))
    assert store.get("profile").cardinality_per_instance == 1


def test_decision_is_numbered_per_project_and_padded_in_its_name(tmp_path: Path) -> None:
    """A decision's id is a global number written padded in its file name; its handle is numbered per project (ADR 0050)."""
    decision = _store(_install(tmp_path)).get("decision")
    assert "{id:04}" in decision.file_pattern
    assert decision.id.type == "number"
    assert decision.handle is not None and decision.handle.format == "ADR {n:04}"


def test_a_plugin_layered_over_the_kernel_overrides_its_kinds_file_pattern(tmp_path: Path) -> None:
    """A plugin that extends the kernel wins over a same-named kind: the numbered test plugin files research as `readme.md`."""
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


def test_bootstrap_seeds_constitution(tmp_path: Path) -> None:
    """The kernel ships a constitution seed: the vault's own rules, scoped by the fields they govern."""
    layout = _layout(tmp_path)
    result = install_bootstrap(layout)
    assert "constitution.md" in result["copied"]
    assert layout.constitution_path.exists()
    parsed = constitution.read(layout.constitution_path)
    assert set(parsed.sections) == {"strength", "evidence", "doc_type", "source_type", "absorbed_into", "nature"}
    assert "felt < asserted < reported < documented < measured" in parsed.sections["strength"]
    assert "evidence" in parsed.sections["evidence"].lower()  # an assessment's strength is read off its evidence
    # A `global` heading is present (may be a placeholder comment).
    assert (tmp_path / "vault" / ".a2kay" / "constitution.md").read_text(encoding="utf-8").count("## global") == 1


def test_existing_constitution_preserved_without_force(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    layout.constitution_path.write_text("## global\n\nmy accrued rule\n", encoding="utf-8")
    second = install_bootstrap(layout)
    assert "constitution.md" in second["skipped"]
    assert "my accrued rule" in layout.constitution_path.read_text(encoding="utf-8")
    # force overwrites back to the seed.
    third = install_bootstrap(layout, force=True)
    assert "constitution.md" in third["copied"]
    assert "my accrued rule" not in layout.constitution_path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("edit", "force", "expected"),
    [
        # A user-edited type YAML must survive a non-force install.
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


@pytest.mark.parametrize(
    ("jobs", "installed"),
    [
        (None, set(BOOTSTRAP_JOB_NAMES)),
        ((), set()),
        (("profile_regen",), {"profile_regen"}),
    ],
)
def test_install_ships_exactly_the_jobs_asked_for(tmp_path: Path, jobs: tuple[str, ...] | None, installed: set[str]) -> None:
    """`jobs=None` ships every bundled job; a tuple ships exactly those, and the plugin's kinds all the same."""
    layout = _layout(tmp_path)
    install_bootstrap(layout, jobs=jobs)
    assert {p.stem for p in layout.jobs_dir.glob("*.py")} == installed
    assert (layout.ontology_dir / "project.yml").exists()


def test_install_refuses_a_job_it_does_not_ship(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="profile-regen"):
        install_bootstrap(_layout(tmp_path), jobs=("profile-regen",))


def test_install_bundles_profile_regen_job_present_but_untrusted(tmp_path: Path) -> None:
    """The regen job ships into the vault jobs dir but does not run until trusted."""
    layout = _layout(tmp_path)
    install_bootstrap(layout)

    for job in BOOTSTRAP_JOB_NAMES:
        assert (layout.jobs_dir / f"{job}.py").exists(), f"missing bundled job: {job}.py"
    records = {r.meta.name: r for r in discover(layout.jobs_dir) if r.valid and r.meta is not None}
    assert "profile-regen" in records
    pr = records["profile-regen"].meta
    assert pr is not None
    assert pr.schedule == "1d"
    assert pr.triggers == ("profile.updated",)
    # The context overlay and the job that regenerated it are retired (mcp-wire-v2).
    assert "intro-regen" not in records
    assert not (layout.jobs_dir / "intro_regen.py").exists()
    assert "project-attachment" in records
    pa = records["project-attachment"].meta
    assert pa is not None
    assert pa.schedule == "1h"
    assert pa.triggers == ("*.created", "*.updated")
    assert TrustStore(layout.trust_path).is_trusted(layout.vault_root, layout.jobs_dir) is False
