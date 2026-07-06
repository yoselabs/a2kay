"""Tests for the bootstrap ontology pack and first-run installer."""

from __future__ import annotations

from pathlib import Path

import pytest

from a2kay.bootstrap.install import BOOTSTRAP_JOB_NAMES, BOOTSTRAP_TYPE_NAMES, install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.services.jobs.manifest import discover
from a2kay.services.jobs.trust import TrustStore
from a2kay.services.ontology_store import OntologyStore


def _layout(tmp_path: Path, instance: str = "kay-test") -> VaultLayout:
    return VaultLayout.resolve(instance, tmp_path / "vault", tmp_path / "config")


def _install(tmp_path: Path, instance: str = "kay-test") -> Path:
    layout = _layout(tmp_path, instance)
    install_bootstrap(layout)
    return layout.ontology_dir


def test_install_creates_all_ten_type_yaml_files(tmp_path: Path) -> None:
    target = _install(tmp_path)
    for type_ in BOOTSTRAP_TYPE_NAMES:
        assert (target / f"{type_}.yml").exists(), f"missing: {type_}.yml"


def test_install_creates_all_ten_templates(tmp_path: Path) -> None:
    _install(tmp_path)
    templates = _layout(tmp_path).templates_dir
    for type_ in BOOTSTRAP_TYPE_NAMES:
        assert (templates / f"{type_}.md").exists(), f"missing: templates/{type_}.md"


def test_bootstrap_installs_into_vault_dot_a2kay(tmp_path: Path) -> None:
    """ADR 0014: bootstrap lands in the vault's `.a2kay/`, not the config home."""
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    assert (layout.vault_root / ".a2kay" / "ontology" / "project.yml").exists()
    # The config home is NOT used for the portable ontology.
    assert not (layout.config_root / "a2kay").exists()


def test_fresh_install_loads_into_ontology_store(tmp_path: Path) -> None:
    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    assert sorted(store.names()) == sorted(BOOTSTRAP_TYPE_NAMES)


def test_bootstrap_type_count_is_ten() -> None:
    assert len(BOOTSTRAP_TYPE_NAMES) == 10


def test_project_requires_card1_timeline_via_composition(tmp_path: Path) -> None:
    """Change 1: project no longer declares `on_create_emit`; the required card-1
    `timeline` companion is derived from composition (auto-emit derivation)."""
    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    project = store.get("project")
    assert project.on_create_emit == ()  # no longer hand-declared
    assert project.composition()["timeline"] == (1, 1, "timeline")  # required card-1


def test_person_and_profile_label_field_is_title(tmp_path: Path) -> None:
    """lean-ontology D-2: every type's single label field is `title`; `person`
    and `profile` no longer use `display_name`."""
    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    for type_ in ("person", "profile"):
        names = {f.name for f in store.get(type_).fields}
        assert "title" in names, f"{type_} must declare a `title` field"
        assert "display_name" not in names, f"{type_} must not declare `display_name`"


def test_profile_is_singleton(tmp_path: Path) -> None:
    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    assert store.get("profile").cardinality_per_instance == 1


def test_timeline_is_one_per_parent(tmp_path: Path) -> None:
    """Change 1: 'one timeline per parent' is now expressed by each parent's
    required card-1 `timeline` composition (not a child-side field)."""
    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    assert not hasattr(store.get("timeline"), "cardinality_per_instance_per_parent")
    assert store.get("project").composition()["timeline"] == (1, 1, "timeline")
    assert store.get("research").composition()["timeline"] == (1, 1, "timeline")


def test_adr_uses_padded_n_pattern(tmp_path: Path) -> None:
    """ADR file_pattern MUST use 4-digit n padding."""
    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    assert "{n:04}" in store.get("adr").file_pattern


def test_research_uses_lowercase_readme(tmp_path: Path) -> None:
    """Per spec: research's filename is lower-case `readme.md`."""
    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    assert store.get("research").file_pattern.endswith("readme.md")
    assert not store.get("research").file_pattern.endswith("README.md")


_EXPECTED_SHAPES = {
    "adr": "leaf",
    "artifact": "leaf",
    "note": "leaf",
    "person": "container",
    "profile": "leaf",
    "project": "container",
    "raw_signal": "leaf",
    "research": "container",
    "scoping_doc": "leaf",
    "timeline": "leaf",
}


def test_every_bootstrap_type_declares_expected_shape(tmp_path: Path) -> None:
    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    for type_, expected in _EXPECTED_SHAPES.items():
        schema = store.get(type_)
        assert schema.shape == expected, f"{type_}: shape={schema.shape!r}, expected {expected!r}"
        # Declared shape agrees with the pattern's inferred shape (no mismatch).
        assert schema.effective_shape() == expected


def test_bootstrap_ontology_raises_no_shape_mismatch(tmp_path: Path) -> None:
    from a2kay.services.validation import check_shape_mismatch  # noqa: PLC0415

    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    for schema in store.schemas.values():
        assert check_shape_mismatch(schema) == [], f"{schema.name} mismatch"


def test_idempotent_install_skips_existing(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    first = install_bootstrap(layout)
    # 10 ontology + 10 templates + 3 bundled jobs.
    assert len(first["copied"]) == 23
    assert first["skipped"] == []
    second = install_bootstrap(layout)
    assert second["copied"] == []
    assert len(second["skipped"]) == 23


def test_user_override_persists_across_reinstall(tmp_path: Path) -> None:
    """A user-edited type YAML must survive a non-force install."""
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    yml = layout.ontology_dir / "project.yml"
    yml.write_text("name: project\nfile_pattern: Initiatives/{id}-{slug}/README.md\n", encoding="utf-8")
    install_bootstrap(layout)
    assert "Initiatives" in yml.read_text(encoding="utf-8")


def test_force_install_overwrites(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    yml = layout.ontology_dir / "project.yml"
    yml.write_text("name: project\nfile_pattern: BAD\n", encoding="utf-8")
    install_bootstrap(layout, force=True)
    assert "Projects/{id}-{slug}/README.md" in yml.read_text(encoding="utf-8")


@pytest.mark.parametrize("type_", BOOTSTRAP_TYPE_NAMES)
def test_every_type_has_matching_template(tmp_path: Path, type_: str) -> None:
    """Bootstrap upserts MUST satisfy template-existence check."""
    target = _install(tmp_path)
    store = OntologyStore(dir_=target)
    store.load()
    # The store re-validates on upsert; we simulate that here.
    store.upsert(store.get(type_))  # should not raise TemplateMissingError


def test_install_bundles_profile_regen_job_present_but_untrusted(tmp_path: Path) -> None:
    """The regen job ships into the vault jobs dir but does not run until trusted."""
    layout = _layout(tmp_path)
    install_bootstrap(layout)

    for job in BOOTSTRAP_JOB_NAMES:
        assert (layout.jobs_dir / f"{job}.py").exists(), f"missing bundled job: {job}.py"
    # The bundled job is discoverable as a valid job declaring its trigger + schedule.
    records = {r.meta.name: r for r in discover(layout.jobs_dir) if r.valid and r.meta is not None}
    assert "profile-regen" in records
    pr = records["profile-regen"].meta
    assert pr.schedule == "1d"
    assert pr.triggers == ("profile.updated",)
    # intro-regen also ships: a periodic digest — schedule, but NO triggers.
    assert "intro-regen" in records
    ir = records["intro-regen"].meta
    assert ir.schedule == "1d"
    assert not ir.triggers
    # project-attachment ships: reactive triggers on the projecting kind + a backstop schedule.
    assert "project-attachment" in records
    pa = records["project-attachment"].meta
    assert pa.schedule == "1h"
    assert pa.triggers == ("artifact.created", "artifact.updated")
    # A fresh vault is NOT trusted, so the bundled jobs will not run.
    assert TrustStore(layout.trust_path).is_trusted(layout.vault_root, layout.jobs_dir) is False
