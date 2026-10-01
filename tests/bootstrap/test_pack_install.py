"""Pack-aware installer: kernel default, k layering, clean-slate, marker."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ruamel.yaml import YAML

from a2kay.bootstrap import install
from a2kay.bootstrap.install import (
    install_bootstrap,
    pack_kinds,
    resolve_pack_chain,
)
from a2kay.core.layout import VaultLayout
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path

_KERNEL_KINDS = {
    "note",
    "person",
    "project",
    "artifact",
    "timeline",
    "research",
    "decision",
    "source",
    "signal",
    "purchase_list",
    "register",
    "register_item",
    "journal",
    "stage",
    "dropped_file",
    "call",
}
_K_ADDS = {"scoping_doc", "company"}
#: Installed on every vault whatever the pack (ADR 0037).
_CORE = {"ask", "profile"}
# Core kinds stored inline in their owner (ADR 0038): a definition file, never a file kind.
_CORE_INLINE: set[str] = set()  # `statement` moved to the kernel pack (a2kay-dhl.4)


def _layout(tmp_path: Path, instance: str = "kay-test") -> VaultLayout:
    return VaultLayout.resolve(instance, tmp_path / "vault", tmp_path / "config")


def _installed_kinds(layout: VaultLayout) -> set[str]:
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    return set(store.names())


def test_default_pack_is_kernel_only(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    kinds = _installed_kinds(layout)
    assert kinds == _KERNEL_KINDS | _CORE
    assert _K_ADDS.isdisjoint(kinds), "kernel must not ship scoping_doc/company"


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


def test_k_pack_layers_over_kernel(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")
    kinds = _installed_kinds(layout)
    assert kinds >= _KERNEL_KINDS
    assert kinds >= _K_ADDS
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    # k overrides research/project with the Robin convention (padded numeric id, K paths).
    assert store.get("research").file_pattern == "Researches/{id:03}-{slug}/readme.md"
    assert store.get("project").file_pattern == "Projects/{id:03}-{slug}/README.md"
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
    install_bootstrap(layout, pack="k")
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    company = {f.name for f in store.get("company").fields}
    assert {"aliases", "legal_name", "website", "country"} <= company
    person = {f.name for f in store.get("person").fields}
    assert {"aliases", "legal_name", "website"} <= person


def test_clean_slate_installs_only_the_core_kinds(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    result = install_bootstrap(layout, pack="none")
    assert result == {
        "copied": ["ontology/ask.yml", "ontology/profile.yml", "templates/ask.md", "templates/profile.md"],
        "skipped": [],
    }
    assert {p.stem for p in layout.ontology_dir.glob("*.yml")} == _CORE | _CORE_INLINE
    # No pack jobs either: a power user builds the rest via register.
    assert list(layout.jobs_dir.glob("*.py")) == []
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    assert set(store.names()) == _CORE
    assert set(store.inline_kinds) == _CORE_INLINE


def test_preexisting_user_file_not_clobbered(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    yml = layout.ontology_dir / "project.yml"
    yml.write_text("name: project\nfile_pattern: Initiatives/{slug}/README.md\n", encoding="utf-8")
    second = install_bootstrap(layout)
    assert "ontology/project.yml" in second["skipped"]
    assert "Initiatives" in yml.read_text(encoding="utf-8")


def test_force_refreshes_pack(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout)
    yml = layout.ontology_dir / "project.yml"
    yml.write_text("name: project\nfile_pattern: BAD\n", encoding="utf-8")
    install_bootstrap(layout, force=True)
    assert "Projects/{slug}/README.md" in yml.read_text(encoding="utf-8")


def test_marker_records_installed_chain(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")
    assert layout.pack_marker.exists()
    marker = YAML(typ="safe").load(layout.pack_marker.read_text(encoding="utf-8"))
    assert marker["installed"] == ["kernel", "k"]
    assert marker["version"] == 1


def test_marker_records_empty_for_clean_slate(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="none")
    marker = YAML(typ="safe").load(layout.pack_marker.read_text(encoding="utf-8"))
    assert marker["installed"] == []


def test_resolve_pack_chain_is_base_first() -> None:
    assert resolve_pack_chain("kernel") == ["kernel"]
    assert resolve_pack_chain("k") == ["kernel", "k"]


def test_pack_kinds_merges_bases() -> None:
    assert set(pack_kinds("kernel")) == _KERNEL_KINDS
    assert set(pack_kinds("k")) == _KERNEL_KINDS | _K_ADDS
    assert pack_kinds("none") == []


def test_subject_kinds_support_statements(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    install_bootstrap(layout, pack="k")
    store = OntologyStore(dir_=layout.ontology_dir)
    store.load()
    for kind in ("company", "person", "project", "research", "decision"):
        assert any(f.name == "statements" for f in store.get(kind).fields), f"{kind} should support statements"
    for kind in ("note", "timeline", "artifact"):
        assert not any(f.name == "statements" for f in store.get(kind).fields), f"{kind} must not"


def test_a_kind_name_that_is_not_a_plain_word_still_writes_valid_yaml(tmp_path: Path) -> None:
    """The marker used to be built by string concatenation, so a kind containing `:`
    or starting with `-` produced a file that is not YAML — and it is read back with
    a YAML parser. Kind names come from a pack manifest, which a vault can supply."""
    layout = _layout(tmp_path)
    layout.dot_a2kay.mkdir(parents=True, exist_ok=True)

    install._write_marker(layout, ["note", "a: b", "-leading-dash", "yes"])

    loaded = YAML(typ="safe").load(layout.pack_marker.read_text(encoding="utf-8"))
    assert loaded["installed"] == ["note", "a: b", "-leading-dash", "yes"]
