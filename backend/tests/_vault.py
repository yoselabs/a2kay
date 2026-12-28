"""A fresh vault for a test: `a2kay init`, then open it (init-only-vaults D2).

Opening refuses a folder that is not a vault, and almost every test starts from an empty
temp folder, so tests init first. Init is idempotent, so a test that reopens a vault can
call this again.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from ruamel.yaml import YAML

from a2kay.app import Components, build_components, init_vault
from a2kay.bootstrap.install import install_aspects, install_bootstrap
from a2kay.core.schema import EntityType, IdSpec
from a2kay.core.vault.layout import VaultLayout
from a2kay.core.vault.vault_config import config_path

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.services.ontology_store import OntologyStore

#: Kinds only tests install (see `fixture_kinds/note.yml`).
FIXTURE_KINDS = Path(__file__).parent / "fixture_kinds"


#: Plugins only tests install (see `fixture_plugins/crm`): a folder each, like a bundled plugin.
FIXTURE_PLUGINS = Path(__file__).parent / "fixture_plugins"


#: The test-only plugin that files its kinds under numeric ids (`fixture_plugins/numbered`), layered over the kernel.
NUMBERED = "numbered"


def install_numbered_kinds(ontology_dir: Path, only: Collection[str] | None = None) -> None:
    """Copy the numbered plugin's kinds over a kernel vault's, as that plugin extending the kernel would.

    ``only`` limits it to those file names and the ones the vault lacks: an install leaves a file the vault already had alone.
    """
    for src in (FIXTURE_PLUGINS / NUMBERED / "ontology").glob("*.yml"):
        if only is None or src.name in only or not (ontology_dir / src.name).exists():
            shutil.copyfile(src, ontology_dir / src.name)


def install_plugin(layout: VaultLayout, *, plugin: str | Sequence[str], force: bool = False) -> dict[str, list[str]]:
    """`install_bootstrap`, which also knows the test-only ``numbered`` plugin (installed as the kernel plus its kinds)."""
    installed = install_bootstrap(layout, plugin="kernel" if plugin == NUMBERED else plugin, force=force)
    if plugin == NUMBERED:
        install_numbered_kinds(layout.ontology_dir, {rel.removeprefix("ontology/") for rel in installed["copied"]})
    return installed


def init_plugin_vault(
    instance: str = "default", *, plugin: str | None = None, vault_root: Path | None = None, config_root: Path | None = None
) -> VaultLayout:
    """`init_vault`, which also knows the test-only ``numbered`` plugin."""
    existed = VaultLayout.resolve(instance, vault_root or Path.cwd(), config_root).is_vault()
    layout = init_vault(instance, plugin="kernel" if plugin == NUMBERED else plugin, vault_root=vault_root, config_root=config_root)
    if plugin == NUMBERED and not existed:
        install_numbered_kinds(layout.ontology_dir)
    return layout


def install_fixture_plugin(layout: VaultLayout, name: str) -> list[str]:
    """Install a test-only plugin's aspects into a vault, as installing a plugin does; the files written."""
    source = FIXTURE_PLUGINS / name
    installed = install_aspects(layout, name, source)
    kinds = list((source / "ontology").glob("*.yml"))
    if kinds:
        yaml = YAML(typ="safe")
        marker = yaml.load(layout.plugin_marker.read_text())
        marker["installed"] = list(dict.fromkeys([*marker["installed"], name]))
        marker.setdefault("catalog", {})[name] = yaml.load((source / "plugin.yml").read_text())
        layout.plugin_marker.write_text(json.dumps(marker))
        for kind in kinds:
            shutil.copyfile(kind, layout.ontology_dir / kind.name)
            installed.append(f"ontology/{kind.name}")
    return installed


def install_fixture_kinds(ontology_dir: Path) -> None:
    """Copy the test-only kinds into a vault's ontology folder, beside its plugin's."""
    for src in FIXTURE_KINDS.glob("*.yml"):
        shutil.copyfile(src, ontology_dir / src.name)


def add_timeline_companion(ontology: OntologyStore) -> None:
    """Give `project` and `research` a test-only `timeline` child they emit on create.

    The engine creates every kind a kind lists in `on_create_emit` beside a new entity.
    ontology-v2 left no shipped kind declaring one, so tests that cover the mechanism add
    it. Persisted, so a vault reopened afterwards keeps it.
    """
    ontology.upsert(
        EntityType(
            id=IdSpec(type="given"),
            name="timeline",
            file_pattern="{parent_path}/timeline.md",
            shape="leaf",
            parents=("project", "research"),
            when_to_use="A test-only dated log, one per project or research.",
        )
    )
    for kind in ("project", "research"):
        schema = ontology.get(kind)
        ontology.upsert(schema.model_copy(update={"on_create_emit": (*schema.on_create_emit, "timeline")}))


def write_config(vault: Path, text: str) -> None:
    """Add ``text`` to the vault's `.a2kay/config.yml`, keeping what init wrote there."""
    path = config_path(vault)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text((path.read_text(encoding="utf-8") if path.is_file() else "") + text, encoding="utf-8")


def init_test_vault(
    instance: str = "default",
    vault_root: Path | None = None,
    config_root: Path | None = None,
    plugin: str | None = None,
    *,
    fixture_plugins: Collection[str] = (),
    sensitivity: bool = False,
) -> VaultLayout:
    """A vault's files, made as `a2kay init` makes them, plus the test kinds; nothing opened.
    ``fixture_plugins`` names the test-only plugins installed first. ``sensitivity`` sets
    ``sensitivity: on`` in the vault's config.yml: the product default is off, so a test of withheld
    content turns it on."""
    layout = init_plugin_vault(instance, vault_root=vault_root, config_root=config_root, plugin=plugin)
    if plugin != "none":
        install_fixture_kinds(layout.ontology_dir)
    for name in fixture_plugins:
        install_fixture_plugin(layout, name)
    if sensitivity:
        write_config(layout.vault_root, "sensitivity: on\n")
    return layout


def init_and_build(
    instance: str = "default",
    vault_root: Path | None = None,
    config_root: Path | None = None,
    plugin: str | None = None,
    *,
    fixture_plugins: Collection[str] = (),
    sensitivity: bool = False,
) -> Components:
    """A vault made as `a2kay init` makes it, plus the test kinds, opened (`init_test_vault`, then open)."""
    init_test_vault(instance, vault_root, config_root, plugin, fixture_plugins=fixture_plugins, sensitivity=sensitivity)
    return build_components(instance, vault_root=vault_root, config_root=config_root)
