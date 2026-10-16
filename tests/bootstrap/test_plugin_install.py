"""Plugin-aware installer: kernel default, k layering, clean-slate, marker."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from a2kay.bootstrap.install import (
    install_bootstrap,
    plugin_kinds,
    removed_concepts,
    resolve_plugin_chain,
)
from a2kay.core.field_types import type_family
from a2kay.core.layout import PROMPT_STUB, VaultLayout
from a2kay.core.schema import field_type_clashes
from a2kay.services.ontology_store import OntologyStore
from tests._vault import install_plugin

_KERNEL_KINDS = {
    "person",
    "project",
    "research",
    "source",
    "call",
    "artifact",
    "signal",
    "claim",
    "option",
    "decision",
    "question",
    "probe",
    "list",
    "list_item",
    "capture",
    "journal",
    "company",
}
#: Installed on every vault whatever the plugin (ADR 0037).
_CORE = {"ask", "profile"}
# Core kinds stored inline in their owner (ADR 0038): a definition file, never a file kind.
_CORE_INLINE: set[str] = set()  # `statement` moved to the kernel plugin (a2kay-dhl.4)


def _layout(tmp_path: Path, instance: str = "kay-test") -> VaultLayout:
    return VaultLayout.resolve(instance, tmp_path / "vault", tmp_path / "config")


def _installed_kinds(layout: VaultLayout) -> set[str]:
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    return set(store.names())


def test_default_plugin_is_kernel_only(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    kinds = _installed_kinds(layout)
    assert kinds == _KERNEL_KINDS | _CORE


def test_kernel_project_and_research_are_slug_soft(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    for kind in ("project", "research", "person"):
        schema = store.get(kind)
        id_field = next((f for f in schema.fields if f.name == "id"), None)
        assert id_field is None or id_field.required is False, f"{kind} id must be optional in kernel"
    assert store.get("project").file_pattern == "Projects/{slug}/README.md"
    assert store.get("research").file_pattern == "Researches/{slug}/README.md"
    assert store.get("company").file_pattern == "Companies/{slug}/README.md"


def test_a_person_names_its_employers_and_the_profile_agrees_on_the_type(tmp_path: Path) -> None:
    """`employer` is one type across kernel kinds (ADR 0042 item 14): the core profile and the kernel person share it."""
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    employer = next(f for f in store.get("person").fields if f.name == "employer")
    assert (employer.type, employer.required) == ("set[link[company]]", False)
    assert type_family(employer.type) == type_family(next(f for f in store.get("profile").fields if f.name == "employer").type)
    assert field_type_clashes(store.schemas.values()) == []


def test_a_plugin_over_the_kernel_overrides_its_file_patterns(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_plugin(layout, plugin="numbered")
    kinds = _installed_kinds(layout)
    assert kinds >= _KERNEL_KINDS
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    # The numbered test plugin overrides research/project with padded numeric ids.
    assert store.get("research").file_pattern == "Researches/{id:03}-{slug}/readme.md"
    assert store.get("project").file_pattern == "Projects/{id:03}-{slug}/README.md"
    # company is a kernel kind; the plugin's override of it still applies.
    assert store.get("company").file_pattern == "Companies/{id:03}-{slug}/README.md"
    # The folder holds the id, so the numbered kind declares no frontmatter id field.
    assert not any(f.name == "id" for f in store.get("research").fields)


def test_kernel_kinds_declare_identity_conventions(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    for kind in _KERNEL_KINDS:
        names = {f.name for f in store.get(kind).fields}
        assert {"aliases", "legal_name"} <= names, f"{kind} missing identity fields"
        for fname in ("aliases", "legal_name"):
            assert next(f for f in store.get(kind).fields if f.name == fname).required is False


def test_company_declares_enrichment_fields(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    company = {f.name for f in store.get("company").fields}
    assert {"aliases", "legal_name", "website", "country"} <= company
    person = {f.name for f in store.get("person").fields}
    assert {"aliases", "legal_name", "website"} <= person


def test_clean_slate_installs_only_the_core_kinds(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    result = install_bootstrap(layout, plugin="none")
    assert result == {
        "copied": ["ontology/ask.yml", "ontology/profile.yml"],
        "skipped": [],
    }
    assert {p.stem for p in layout.ontology_dir.glob("*.yml")} == _CORE | _CORE_INLINE
    # No plugin jobs either: a power user builds the rest via register.
    assert list(layout.jobs_dir.glob("*.py")) == []
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    assert set(store.names()) == _CORE
    assert set(store.inline_kinds) == _CORE_INLINE


def test_preexisting_user_file_not_clobbered(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    yml = layout.ontology_dir / "project.yml"
    yml.write_text("name: project\nfile_pattern: Initiatives/{slug}/README.md\nshape: container\n", encoding="utf-8")
    second = install_bootstrap(layout)
    assert "ontology/project.yml" in second["skipped"]
    assert "Initiatives" in yml.read_text(encoding="utf-8")


def test_force_refreshes_plugin(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    yml = layout.ontology_dir / "project.yml"
    yml.write_text("name: project\nfile_pattern: BAD\nshape: leaf\n", encoding="utf-8")
    install_bootstrap(layout, force=True)
    assert "Projects/{slug}/README.md" in yml.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("plugin", "installed"),
    [
        pytest.param("kernel", ["kernel"], id="installed-chain"),
        pytest.param("none", [], id="empty-for-clean-slate"),
    ],
)
def test_marker_records_installed_chain(tmp_path: Path, plugin: str, installed: list[str]) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout, plugin=plugin)
    assert layout.plugin_marker.exists()
    marker = YAML(typ="safe").load(layout.plugin_marker.read_text(encoding="utf-8"))
    assert marker["installed"] == installed
    assert marker["version"] == 1


def test_resolve_plugin_chain_is_base_first() -> None:
    assert resolve_plugin_chain("kernel") == ["kernel"]


def test_a_layered_plugin_installs_its_bases_first_and_overrides_their_kinds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tree = tmp_path / "tree"
    _fake_plugins(
        tree,
        monkeypatch,
        {"base": "name: base\nkinds: [thing]\n", "over": "name: over\nextends: base\nkinds: [thing, extra]\n"},
    )
    for folder, kind, pattern in (
        ("base", "thing", "Things/{slug}.md"),
        ("over", "thing", "Things/{id}-{slug}.md"),
        ("over", "extra", "Extra/{slug}.md"),
    ):
        (tree / "plugins" / folder / "ontology" / f"{kind}.yml").write_text(
            f"name: {kind}\nfile_pattern: {pattern}\nshape: leaf\nwhen_to_use: A fictional {kind}.\n", encoding="utf-8"
        )
    assert resolve_plugin_chain("over") == ["base", "over"]
    assert plugin_kinds("over") == ["thing", "extra"]
    layout = _layout(tmp_path)
    install_bootstrap(layout, plugin="over", jobs=())
    assert YAML(typ="safe").load(layout.plugin_marker.read_text(encoding="utf-8"))["installed"] == ["base", "over"]
    assert {p.stem for p in layout.ontology_dir.glob("*.yml")} == {"thing", "extra"}
    assert "{id}" in (layout.ontology_dir / "thing.yml").read_text(encoding="utf-8")


def test_an_unknown_plugin_is_refused_naming_the_ones_that_exist(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"unknown ontology plugin 'gizmo'.*kernel") as exc:
        install_bootstrap(_layout(tmp_path), plugin="gizmo")
    assert "none" in str(exc.value)
    assert not _layout(tmp_path).plugin_marker.exists()


def test_plugin_kinds_merges_bases() -> None:
    assert set(plugin_kinds("kernel")) == _KERNEL_KINDS
    assert plugin_kinds("none") == []


def test_no_shipped_kind_carries_statements(tmp_path: Path) -> None:
    """ontology-v2 replaced inline statements with first-class claims."""
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    for kind in store.names():
        assert not any(f.name == "statements" for f in store.get(kind).fields), f"{kind} must not"


def _fake_plugins(base: Path, monkeypatch: pytest.MonkeyPatch, manifests: dict[str, str]) -> None:
    """A bootstrap tree whose ``plugins/`` holds only these manifests (folder -> plugin.yml text)."""
    for folder, text in manifests.items():
        (base / "plugins" / folder / "ontology").mkdir(parents=True)
        (base / "plugins" / folder / "plugin.yml").write_text(text, encoding="utf-8")
    (base / "core" / "ontology").mkdir(parents=True)
    monkeypatch.setattr("a2kay.bootstrap.install._bootstrap_root", lambda: base)


def test_a_plugin_whose_required_plugin_is_missing_does_not_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_plugins(tmp_path / "tree", monkeypatch, {"crm": "name: crm\nrequires: [mail, calendar]\n", "mail": "name: mail\n"})
    layout = _layout(tmp_path)
    with pytest.raises(ValueError, match=r"requires .mail., .calendar.") as exc:
        install_bootstrap(layout, plugin="crm")
    assert "not installed" in str(exc.value)
    assert not layout.plugin_marker.exists()


def test_required_plugins_installed_alongside_satisfy_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_plugins(tmp_path / "tree", monkeypatch, {"crm": "name: crm\nrequires: [mail]\n", "mail": "name: mail\n"})
    layout = _layout(tmp_path)
    install_bootstrap(layout, plugin=["crm", "mail"], jobs=())
    assert YAML(typ="safe").load(layout.plugin_marker.read_text(encoding="utf-8"))["installed"] == ["crm", "mail"]


def test_two_plugins_with_one_name_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_plugins(tmp_path / "tree", monkeypatch, {"crm": "name: crm\n", "crm2": "name: crm\n"})
    with pytest.raises(ValueError, match="duplicate plugin name 'crm'"):
        install_bootstrap(_layout(tmp_path), plugin="crm")


def test_nothing_init_ships_teaches_a_removed_concept() -> None:
    """Every kind, aspect, seed, job and stub `init` can write states today's design (CONTEXT.md, ADR 0042 and 0043)."""
    shipped = Path(str(files("a2kay.bootstrap")))
    texts = {
        str(p.relative_to(shipped)): p.read_text(encoding="utf-8")
        for folder in ("core", "plugins", "jobs")
        for p in (shipped / folder).rglob("*")
        if p.suffix in {".yml", ".md", ".py"}
    }
    assert texts, "found no shipped files"
    texts["prompt.md (stub)"] = PROMPT_STUB
    stale = {name: found for name, text in texts.items() if (found := removed_concepts(text))}
    assert stale == {}


@pytest.mark.parametrize(
    ("text", "removed"),
    [
        ("## statements\n", 1),
        ("a decision's Y-statement", 0),
        ("`corroborated` beats", 1),
        ("lands as `dropped_file` with `status: unlinked`", 1),
        ("a register_item", 1),
        ("a pack ships", 1),
        ("children:\n  decision: 0..n", 1),
        ("decided_by: owner", 1),
        ("a plugin, a signal, a claim, a list", 0),
    ],
)
def test_removed_concepts_names_each_stale_term(text: str, removed: int) -> None:
    assert len(removed_concepts(text)) == removed
