from __future__ import annotations

import functools
import hashlib
import io
import json
import shutil
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

from atomic_io import atomic_write_text
from ruamel.yaml import YAML

from a2kay.core.vault.layout import CONSTITUTION_STUB, PROMPT_STUB

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.core.vault.layout import VaultLayout

NONE_PLUGIN = "none"
DEFAULT_PLUGIN = "kernel"

_MARKER_VERSION = 1

_yaml = YAML(typ="safe")


def _bootstrap_root() -> Path:
    return Path(str(files("a2kay.bootstrap")))


def _plugin_dir(plugin: str) -> Path:
    return _bootstrap_root() / "plugins" / plugin


class _Manifest(TypedDict, total=False):
    """The keys of a ``plugin.yml`` this module reads; the file carries others (``description``, ``groups``, guidance)."""

    name: str
    extends: str
    requires: list[str]
    kinds: list[str]


def _load_manifest(plugin: str) -> _Manifest:
    manifest_path = _plugin_dir(plugin) / "plugin.yml"
    if not manifest_path.exists():
        bundled = sorted(m.parent.name for m in (_bootstrap_root() / "plugins").glob("*/plugin.yml"))
        msg = f"unknown ontology plugin {plugin!r}: a2kay bundles {', '.join(bundled)}; {NONE_PLUGIN!r} installs no plugin"
        raise ValueError(msg)
    return _yaml.load(manifest_path.read_text(encoding="utf-8")) or {}


def _refuse_duplicate_names() -> None:
    seen: dict[str, str] = {}
    for manifest_path in sorted((_bootstrap_root() / "plugins").glob("*/plugin.yml")):
        folder = manifest_path.parent.name
        name = _load_manifest(folder).get("name", folder)
        if name != folder or name in seen:
            msg = f"duplicate plugin name {name!r}: declared by {seen.get(name, folder)!r} and {folder!r}"
            raise ValueError(msg)
        seen[name] = folder


def _refuse_missing_requires(chain: list[str]) -> None:
    for name in chain:
        missing = [r for r in _load_manifest(name).get("requires") or () if r not in chain]
        if missing:
            msg = f"plugin {name!r} requires {', '.join(map(repr, missing))}, which {'is' if len(missing) == 1 else 'are'} not installed"
            raise ValueError(msg)


def resolve_plugin_chain(plugin: str) -> list[str]:
    chain: list[str] = []
    seen: set[str] = set()
    current: str | None = plugin
    while current is not None:
        if current in seen:
            msg = f"cyclic plugin extends chain at {current!r}"
            raise ValueError(msg)
        seen.add(current)
        manifest = _load_manifest(current)
        chain.append(current)
        current = manifest.get("extends")
    chain.reverse()
    return chain


def resolve_plugins(plugins: str | Sequence[str]) -> list[str]:
    chain: list[str] = []
    for root in [plugins] if isinstance(plugins, str) else plugins:
        chain.extend(name for name in resolve_plugin_chain(root) if name not in chain)
    return chain


def plugin_kinds(plugin: str) -> list[str]:
    if plugin == NONE_PLUGIN:
        return []
    names: list[str] = []
    for name in resolve_plugin_chain(plugin):
        for kind in _load_manifest(name).get("kinds", []):
            if kind not in names:
                names.append(kind)
    return names


def _write_marker(layout: VaultLayout, installed: list[str]) -> None:
    buf = io.StringIO()
    _yaml.dump({"version": _MARKER_VERSION, "installed": list(installed)}, buf)
    layout.plugin_marker.write_text(buf.getvalue(), encoding="utf-8")


def _aspect_files(plugin: str, plugin_dir: Path) -> dict[str, Path]:
    return {f"aspects/{plugin}.{yml.name}": yml for yml in sorted((plugin_dir / "aspects").glob("*.yml"))}


def install_aspects(layout: VaultLayout, plugin: str, plugin_dir: Path) -> list[str]:
    layout.aspects_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for rel, src in _aspect_files(plugin, plugin_dir).items():
        shutil.copyfile(src, layout.dot_a2kay / rel)
        written.append(rel)
    return written


def _dest_path(rel: str, dest_dirs: dict[str, Path], layout: VaultLayout) -> Path:
    if "/" in rel:
        subdir, filename = rel.split("/", 1)
        return dest_dirs[subdir] / filename
    return layout.dot_a2kay / rel


def install_bootstrap(
    layout: VaultLayout,
    *,
    plugin: str | Sequence[str] = DEFAULT_PLUGIN,
    force: bool = False,
) -> dict[str, list[str]]:
    chain: list[str] = [] if plugin in (NONE_PLUGIN, [NONE_PLUGIN]) else resolve_plugins(plugin)
    _refuse_duplicate_names()
    _refuse_missing_requires(chain)
    target_ontology = layout.ontology_dir
    target_ontology.mkdir(parents=True, exist_ok=True)

    plan: dict[str, Path] = {}
    for name, plugin_dir in [("core", _bootstrap_root() / "core"), *((name, _plugin_dir(name)) for name in chain)]:
        for yml in sorted((plugin_dir / "ontology").glob("*.yml")):
            plan[f"ontology/{yml.name}"] = yml
        plan.update(_aspect_files(name, plugin_dir))

    dest_dirs = {"ontology": target_ontology, "aspects": layout.aspects_dir}
    if any(rel.startswith("aspects/") for rel in plan):
        layout.aspects_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    skipped: list[str] = []
    for rel, src in plan.items():
        dst = _dest_path(rel, dest_dirs, layout)
        if dst.exists() and not force:
            skipped.append(rel)
        else:
            shutil.copyfile(src, dst)
            copied.append(rel)

    if layout.constitution_path.exists():
        skipped.append("constitution.md")
    else:
        atomic_write_text(layout.constitution_path, CONSTITUTION_STUB)
        copied.append("constitution.md")
    _write_marker(layout, chain)
    record_shipped(layout, shipped_ontology(chain))
    record_shipped_seeds(layout, shipped_seeds())
    return {"copied": copied, "skipped": skipped}


def shipped_ontology(chain: Sequence[str]) -> dict[str, Path]:
    shipped: dict[str, Path] = {}
    for plugin_dir in (_bootstrap_root() / "core", *(_plugin_dir(name) for name in chain)):
        shipped.update({yml.name: yml for yml in sorted((plugin_dir / "ontology").glob("*.yml"))})
    return shipped


def kind_digest(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001
        return None
    return _text_digest(text)


@functools.lru_cache(maxsize=1024)
def _text_digest(text: str) -> str | None:
    try:
        doc = _yaml.load(text)
    except Exception:  # noqa: BLE001
        return None
    return hashlib.sha256(json.dumps(doc, sort_keys=True, default=str).encode()).hexdigest()


def shipped_seeds() -> dict[str, str]:
    return {"prompt.md": PROMPT_STUB, "constitution.md": CONSTITUTION_STUB}


def seed_path(layout: VaultLayout, name: str) -> Path:
    return layout.dot_a2kay / name


def seed_digest(text: str) -> str:
    return hashlib.sha256("\n".join(line.rstrip() for line in text.splitlines()).strip().encode()).hexdigest()


def read_ledger(layout: VaultLayout) -> dict[str, str]:
    try:
        raw = _yaml.load(layout.shipped_ledger.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in cast("dict[object, object]", raw).items()} if isinstance(raw, dict) else {}


def record_shipped(layout: VaultLayout, shipped: dict[str, Path]) -> None:
    _extend_ledger(
        layout,
        {
            name: digest
            for name, src in shipped.items()
            if (dst := layout.ontology_dir / name).is_file() and (digest := kind_digest(src)) is not None and digest == kind_digest(dst)
        },
    )


def record_shipped_seeds(layout: VaultLayout, seeds: dict[str, str]) -> None:
    _extend_ledger(
        layout,
        {
            name: digest
            for name, text in seeds.items()
            if (dst := seed_path(layout, name)).is_file() and (digest := seed_digest(text)) == seed_digest(dst.read_text(encoding="utf-8"))
        },
    )


def _extend_ledger(layout: VaultLayout, updated: dict[str, str]) -> None:
    ledger = read_ledger(layout)
    if ledger | updated != ledger:
        buf = io.StringIO()
        _yaml.dump(dict(sorted((ledger | updated).items())), buf)
        layout.shipped_ledger.write_text(buf.getvalue(), encoding="utf-8")


__all__ = [
    "DEFAULT_PLUGIN",
    "NONE_PLUGIN",
    "install_aspects",
    "install_bootstrap",
    "kind_digest",
    "plugin_kinds",
    "read_ledger",
    "record_shipped",
    "record_shipped_seeds",
    "resolve_plugin_chain",
    "resolve_plugins",
    "seed_digest",
    "seed_path",
    "shipped_ontology",
    "shipped_seeds",
]
