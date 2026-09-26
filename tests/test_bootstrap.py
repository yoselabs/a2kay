"""Tests for the bootstrap ontology packs and first-run installer.

Pack model: the neutral ``kernel`` is the default; the ``k`` pack layers Robin's
flavor over it (see tests/bootstrap/test_pack_install.py for the pack mechanics).
These tests assert the shipped kind definitions — K-specific shapes install
``pack="k"``; universal shapes install the default kernel.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import BOOTSTRAP_JOB_NAMES, install_bootstrap, pack_kinds
from a2kay.core import constitution
from a2kay.core.layout import VaultLayout
from a2kay.services.jobs.manifest import discover
from a2kay.services.jobs.trust import TrustStore
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path

_K_KINDS = [*pack_kinds("k"), "profile"]  # kernel + k additions + the core kind (ADR 0037)


def _layout(tmp_path: Path, instance: str = "kay-test") -> VaultLayout:
    return VaultLayout.resolve(instance, tmp_path / "vault", tmp_path / "config")


def _install_k(tmp_path: Path, instance: str = "kay-test") -> Path:
    layout = _layout(tmp_path, instance)
    install_bootstrap(layout, pack="k")
    return layout.ontology_dir


def _store(target: Path) -> OntologyStore:
    store = OntologyStore(dir_=target)
    store.load()
    return store


def test_k_install_creates_all_type_yaml_files(tmp_path: Path) -> None:
    target = _install_k(tmp_path)
    for type_ in _K_KINDS:
        assert (target / f"{type_}.yml").exists(), f"missing: {type_}.yml"


def test_k_install_creates_all_templates(tmp_path: Path) -> None:
    _install_k(tmp_path)
    templates = _layout(tmp_path).templates_dir
    for type_ in _K_KINDS:
        assert (templates / f"{type_}.md").exists(), f"missing: templates/{type_}.md"


def test_bootstrap_installs_into_vault_dot_a2kay(tmp_path: Path) -> None:
    """ADR 0014: bootstrap lands in the vault's `.a2kay/`, not the config home."""
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")
    assert (layout.vault_root / ".a2kay" / "ontology" / "project.yml").exists()
    # The config home is NOT used for the portable ontology.
    assert not (layout.config_root / "a2kay").exists()


def test_fresh_k_install_loads_into_ontology_store(tmp_path: Path) -> None:
    target = _install_k(tmp_path)
    store = _store(target)
    assert sorted(store.names()) == sorted(_K_KINDS)


def test_k_reproduces_todays_kind_set_plus_company(tmp_path: Path) -> None:
    """The k pack reproduces today's 9 kinds and adds `company`."""
    target = _install_k(tmp_path)
    names = set(_store(target).names())
    todays = {"note", "project", "research", "decision", "scoping_doc", "timeline", "artifact", "person", "profile"}
    assert todays <= names
    assert "company" in names


def test_project_requires_card1_timeline_via_composition(tmp_path: Path) -> None:
    """project no longer declares `on_create_emit`; the required card-1 `timeline`
    companion is derived from composition (auto-emit derivation). True in both packs."""
    target = _install_k(tmp_path)
    project = _store(target).get("project")
    assert project.on_create_emit == ()  # no longer hand-declared
    assert project.composition()["timeline"] == (1, 1, "timeline")  # required card-1


def test_person_and_profile_label_field_is_title(tmp_path: Path) -> None:
    """lean-ontology D-2: every type's single label field is `title`."""
    store = _store(_install_k(tmp_path))
    for type_ in ("person", "profile"):
        names = {f.name for f in store.get(type_).fields}
        assert "title" in names, f"{type_} must declare a `title` field"
        assert "display_name" not in names, f"{type_} must not declare `display_name`"


def test_profile_is_singleton_in_k_pack(tmp_path: Path) -> None:
    """profile is a k-pack kind (dropped from the neutral kernel)."""
    store = _store(_install_k(tmp_path))
    assert store.get("profile").cardinality_per_instance == 1


def test_timeline_is_one_per_parent(tmp_path: Path) -> None:
    store = _store(_install_k(tmp_path))
    assert not hasattr(store.get("timeline"), "cardinality_per_instance_per_parent")
    assert store.get("project").composition()["timeline"] == (1, 1, "timeline")
    assert store.get("research").composition()["timeline"] == (1, 1, "timeline")


def test_decision_uses_padded_n_pattern(tmp_path: Path) -> None:
    """Decision file_pattern MUST use 4-digit n padding. decision is a kernel kind."""
    store = _store(_install_k(tmp_path))
    assert "{n:04}" in store.get("decision").file_pattern


def test_k_research_uses_lowercase_readme(tmp_path: Path) -> None:
    """The k pack restores Robin's lower-case `readme.md` convention."""
    store = _store(_install_k(tmp_path))
    assert store.get("research").file_pattern.endswith("readme.md")
    assert not store.get("research").file_pattern.endswith("README.md")


_EXPECTED_SHAPES = {
    "decision": "leaf",
    "artifact": "leaf",
    "note": "leaf",
    "person": "container",
    "profile": "leaf",
    "project": "container",
    "research": "container",
    "scoping_doc": "leaf",
    "timeline": "leaf",
    "company": "container",
    "source": "leaf",
}


def test_every_k_type_declares_expected_shape(tmp_path: Path) -> None:
    store = _store(_install_k(tmp_path))
    for type_, expected in _EXPECTED_SHAPES.items():
        schema = store.get(type_)
        assert schema.shape == expected, f"{type_}: shape={schema.shape!r}, expected {expected!r}"
        assert schema.effective_shape() == expected


def test_k_ontology_raises_no_shape_mismatch(tmp_path: Path) -> None:
    from a2kay.services.validation import check_shape_mismatch  # noqa: PLC0415

    store = _store(_install_k(tmp_path))
    for schema in store.schemas.values():
        assert check_shape_mismatch(schema) == [], f"{schema.name} mismatch"


def test_idempotent_install_skips_existing(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    first = install_bootstrap(layout, pack="k")
    # 18 ontology (kernel's 15 + k's 3 additions) + 18 templates (same split) + 5
    # bundled jobs + 1 constitution seed = 42 for the k chain.
    assert len(first["copied"]) == 44
    assert first["skipped"] == []
    second = install_bootstrap(layout, pack="k")
    assert second["copied"] == []
    assert len(second["skipped"]) == 44


def test_bootstrap_seeds_constitution(tmp_path: Path) -> None:
    """The kernel ships a constitution seed with the pilot's statement rules."""
    layout = _layout(tmp_path)
    result = install_bootstrap(layout, pack="k")
    assert "constitution.md" in result["copied"]
    assert layout.constitution_path.exists()
    parsed = constitution.read(layout.constitution_path)
    assert "statements" in parsed.sections
    stmt = parsed.sections["statements"]
    assert "basis" in stmt.lower()  # confidence-never-becomes-basis rule
    assert "content" in stmt.lower()  # temporal-folds-into-content rule
    # A `global` heading is present (may be a placeholder comment).
    assert (tmp_path / "vault" / ".a2kay" / "constitution.md").read_text(encoding="utf-8").count("## global") == 1


def test_existing_constitution_preserved_without_force(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")
    layout.constitution_path.write_text("## global\n\nmy accrued rule\n", encoding="utf-8")
    second = install_bootstrap(layout, pack="k")
    assert "constitution.md" in second["skipped"]
    assert "my accrued rule" in layout.constitution_path.read_text(encoding="utf-8")
    # force overwrites back to the seed.
    third = install_bootstrap(layout, pack="k", force=True)
    assert "constitution.md" in third["copied"]
    assert "my accrued rule" not in layout.constitution_path.read_text(encoding="utf-8")


def test_user_override_persists_across_reinstall(tmp_path: Path) -> None:
    """A user-edited type YAML must survive a non-force install."""
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")
    yml = layout.ontology_dir / "project.yml"
    yml.write_text("name: project\nfile_pattern: Initiatives/{id}-{slug}/README.md\n", encoding="utf-8")
    install_bootstrap(layout, pack="k")
    assert "Initiatives" in yml.read_text(encoding="utf-8")


def test_force_install_overwrites(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")
    yml = layout.ontology_dir / "project.yml"
    yml.write_text("name: project\nfile_pattern: BAD\n", encoding="utf-8")
    install_bootstrap(layout, pack="k", force=True)
    assert "Projects/{id:03}-{slug}/README.md" in yml.read_text(encoding="utf-8")


@pytest.mark.parametrize("type_", _K_KINDS)
def test_every_type_has_matching_template(tmp_path: Path, type_: str) -> None:
    """Bootstrap upserts MUST satisfy template-existence check."""
    store = _store(_install_k(tmp_path))
    store.upsert(store.get(type_))  # should not raise TemplateMissingError


def test_install_bundles_profile_regen_job_present_but_untrusted(tmp_path: Path) -> None:
    """The regen job ships into the vault jobs dir but does not run until trusted."""
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")

    for job in BOOTSTRAP_JOB_NAMES:
        assert (layout.jobs_dir / f"{job}.py").exists(), f"missing bundled job: {job}.py"
    records = {r.meta.name: r for r in discover(layout.jobs_dir) if r.valid and r.meta is not None}
    assert "profile-regen" in records
    pr = records["profile-regen"].meta
    assert pr is not None
    assert pr.schedule == "1d"
    assert pr.triggers == ("profile.updated",)
    assert "intro-regen" in records
    ir = records["intro-regen"].meta
    assert ir is not None
    assert ir.schedule == "1d"
    assert not ir.triggers
    assert "project-attachment" in records
    pa = records["project-attachment"].meta
    assert pa is not None
    assert pa.schedule == "1h"
    assert pa.triggers == ("artifact.created", "artifact.updated")
    assert TrustStore(layout.trust_path).is_trusted(layout.vault_root, layout.jobs_dir) is False
