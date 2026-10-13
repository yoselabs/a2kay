"""A fresh vault for a test: `a2kay init`, then open it (init-only-vaults D2).

Opening refuses a folder that is not a vault, and almost every test starts from an empty
temp folder, so tests init first. Init is idempotent, so a test that reopens a vault can
call this again.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.app import Components, build_components, init_vault
from a2kay.bootstrap.install import install_aspects
from a2kay.core.schema import EntityType

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.layout import VaultLayout
    from a2kay.services.ontology_store import OntologyStore

#: Kinds only tests install (see `fixture_kinds/note.yml`).
FIXTURE_KINDS = Path(__file__).parent / "fixture_kinds"


#: Plugins only tests install (see `fixture_plugins/crm`): a folder each, like a bundled plugin.
FIXTURE_PLUGINS = Path(__file__).parent / "fixture_plugins"


def install_fixture_plugin(layout: VaultLayout, name: str) -> list[str]:
    """Install a test-only plugin's aspects into a vault, as installing a plugin does; the files written."""
    return install_aspects(layout, name, FIXTURE_PLUGINS / name)


def install_fixture_kinds(ontology_dir: Path) -> None:
    """Copy the test-only kinds into a vault's ontology folder, beside its plugin's."""
    for src in FIXTURE_KINDS.glob("*.yml"):
        shutil.copyfile(src, ontology_dir / src.name)


def add_timeline_companion(ontology: OntologyStore) -> None:
    """Give `project` and `research` a test-only `timeline` child required exactly once.

    The engine still creates every child a kind requires exactly once (`children: {x: "1"}`)
    beside a new entity, and checks there is only one. ontology-v2 left no shipped kind
    declaring one, so tests that cover the mechanism add it. Persisted, so a vault
    reopened afterwards keeps it.
    """
    ontology.upsert(
        EntityType(
            name="timeline",
            file_pattern="{parent_path}/timeline.md",
            shape="leaf",
            when_to_use="A test-only dated log, one per project or research.",
        )
    )
    for kind in ("project", "research"):
        schema = ontology.get(kind)
        ontology.upsert(schema.model_copy(update={"children": {**schema.children, "timeline": "1"}}))


def init_and_build(
    instance: str = "default",
    vault_root: Path | None = None,
    config_root: Path | None = None,
    plugin: str | None = None,
    jobs: Collection[str] | None = None,
    *,
    fixture_plugins: Collection[str] = (),
) -> Components:
    """A vault made as `a2kay init` makes it, plus the test kinds, opened. ``jobs`` picks the
    bundled jobs it ships (``None``: all; a test that runs the scheduler names only its own).
    ``fixture_plugins`` names the test-only plugins installed before it opens."""
    layout = init_vault(instance, vault_root=vault_root, config_root=config_root, plugin=plugin, jobs=jobs)
    if plugin != "none":
        install_fixture_kinds(layout.ontology_dir)
    for name in fixture_plugins:
        install_fixture_plugin(layout, name)
    return build_components(instance, vault_root=vault_root, config_root=config_root)
