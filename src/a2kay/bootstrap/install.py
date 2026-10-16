"""First-run bootstrap installer (plugin-aware).

On instance init we copy a selected **ontology plugin** into the vault's portable
``.a2kay/ontology/`` (ADR 0014) so the config travels with the vault.
A plugin is a self-contained bundle under ``bootstrap/plugins/<name>/`` with a
``plugin.yml`` manifest (``name``, ``description``, optional ``extends``, ``requires``, ``kinds``,
``aspects``), an ``ontology/`` dir of one ``*.yml`` per kind and an ``aspects/`` dir of one ``*.yml`` per
aspect (fields it adds to other kinds, ADR 0042 item 11). Plugins
layer: a plugin that ``extends: kernel`` overrides the kernel's same-named kind and adds its own.

Plugin selection:
- ``kernel`` (default) — the neutral, universal starter ontology.
- ``none`` — clean-slate: install zero kinds; the user builds ontology via
  ``ontology`` verbs.

The installer is idempotent: files that existed **before** this install run are
NOT overwritten by default (a synced ``.a2kay/`` is authoritative). Within a
single run, a later plugin in the chain overrides an earlier one. Use ``force=True``
to refresh the plugin.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from ruamel.yaml import YAML

from a2kay.core.layout import PROMPT_STUB

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.layout import VaultLayout

# The clean-slate sentinel: install no kinds.
NONE_PLUGIN = "none"
DEFAULT_PLUGIN = "kernel"

# Marker schema version (bump if the marker layout changes).
_MARKER_VERSION = 1

# Jobs shipped into a fresh vault's jobs dir (ADR 0016 / ADR 0024). Present on
# install (any non-``none`` plugin), but inert until the vault is trusted for jobs
# (the trust gate). Shared across plugins — not plugin-specific.
BOOTSTRAP_JOB_NAMES: tuple[str, ...] = (
    "profile_regen",
    "project_attachment",
    "adopt_inbox",
    "extract_shared_sources",
    "match_evidence",
)

_yaml = YAML(typ="safe")


def _bootstrap_root() -> Path:
    """Return the package's bootstrap directory as a Path."""
    return Path(str(files("a2kay.bootstrap")))


def _plugin_dir(plugin: str) -> Path:
    return _bootstrap_root() / "plugins" / plugin


def _load_manifest(plugin: str) -> dict[str, Any]:
    manifest_path = _plugin_dir(plugin) / "plugin.yml"
    if not manifest_path.exists():
        bundled = sorted(m.parent.name for m in (_bootstrap_root() / "plugins").glob("*/plugin.yml"))
        msg = f"unknown ontology plugin {plugin!r}: a2kay bundles {', '.join(bundled)}; {NONE_PLUGIN!r} installs no plugin"
        raise ValueError(msg)
    return _yaml.load(manifest_path.read_text(encoding="utf-8")) or {}


def _refuse_duplicate_names() -> None:
    """Two plugins with one name are refused: a manifest's ``name`` is its folder's name.

    A folder declaring another's name would make ``crm.stage`` mean two things.
    """
    seen: dict[str, str] = {}
    for manifest_path in sorted((_bootstrap_root() / "plugins").glob("*/plugin.yml")):
        folder = manifest_path.parent.name
        name = str(_load_manifest(folder).get("name", folder))
        if name != folder or name in seen:
            msg = f"duplicate plugin name {name!r}: declared by {seen.get(name, folder)!r} and {folder!r}"
            raise ValueError(msg)
        seen[name] = folder


def _refuse_missing_requires(chain: list[str]) -> None:
    """Every plugin the chain installs finds the plugins it ``requires`` in the chain, or none installs."""
    for name in chain:
        missing = [r for r in _load_manifest(name).get("requires") or () if r not in chain]
        if missing:
            msg = f"plugin {name!r} requires {', '.join(map(repr, missing))}, which {'is' if len(missing) == 1 else 'are'} not installed"
            raise ValueError(msg)


def resolve_plugin_chain(plugin: str) -> list[str]:
    """Resolve a plugin's ``extends`` chain, base-first, ending with ``plugin``.

    Cycles and missing plugins raise. ``none`` is not a real plugin and must be
    handled by the caller before calling this.
    """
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
    chain.reverse()  # base-first so later plugins override earlier ones
    return chain


def resolve_plugins(plugins: str | Sequence[str]) -> list[str]:
    """The chains of every named plugin, merged base-first without repeats."""
    chain: list[str] = []
    for root in [plugins] if isinstance(plugins, str) else plugins:
        chain.extend(name for name in resolve_plugin_chain(root) if name not in chain)
    return chain


def plugin_kinds(plugin: str) -> list[str]:
    """The resolved kind names a plugin installs (bases merged, later wins)."""
    if plugin == NONE_PLUGIN:
        return []
    names: list[str] = []
    for name in resolve_plugin_chain(plugin):
        for kind in _load_manifest(name).get("kinds", []):
            if kind not in names:
                names.append(kind)
    return names


def _write_marker(layout: VaultLayout, installed: list[str]) -> None:
    """Record which kinds this vault has, through the emitter rather than by hand.

    This used to build the YAML by string concatenation, which is fine until a name
    is not a plain word: a kind containing ``:`` or starting with ``-`` produced a
    file that is not YAML, and the marker is read back with ``YAML(typ="safe")``.
    Kind names come from a plugin manifest, which a vault can supply.
    """
    buf = io.StringIO()
    _yaml.dump({"version": _MARKER_VERSION, "installed": list(installed)}, buf)
    layout.plugin_marker.write_text(buf.getvalue(), encoding="utf-8")


def _aspect_files(plugin: str, plugin_dir: Path) -> dict[str, Path]:
    """A plugin's ``aspects/*.yml`` as the plan entries that install them: ``aspects/<plugin>.<aspect>.yml``.

    The prefix is the plugin's name, so a file cannot declare fields for another plugin (ADR 0042 item 11).
    """
    return {f"aspects/{plugin}.{yml.name}": yml for yml in sorted((plugin_dir / "aspects").glob("*.yml"))}


def install_aspects(layout: VaultLayout, plugin: str, plugin_dir: Path) -> list[str]:
    """Copy the aspects a plugin folder declares into the vault's ``.a2kay/aspects/``; the files written.

    For a plugin that is not bundled (an owner's own, a test's): a bundled one is installed by
    :func:`install_bootstrap`. An aspect already there is replaced: this is the plugin installing.
    """
    layout.aspects_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for rel, src in _aspect_files(plugin, plugin_dir).items():
        shutil.copyfile(src, layout.dot_a2kay / rel)
        written.append(rel)
    return written


def _dest_path(rel: str, dest_dirs: dict[str, Path], layout: VaultLayout) -> Path:
    """Resolve a plan entry to its destination path. A ``subdir/name`` entry lands in
    the matching `.a2kay/` subtree; a slash-less entry is a vault-root artifact
    (e.g. ``constitution.md``, ingestion-constitution)."""
    if "/" in rel:
        subdir, filename = rel.split("/", 1)
        return dest_dirs[subdir] / filename
    return layout.dot_a2kay / rel


def install_bootstrap(
    layout: VaultLayout,
    *,
    plugin: str | Sequence[str] = DEFAULT_PLUGIN,
    force: bool = False,
    jobs: Collection[str] | None = None,
) -> dict[str, list[str]]:
    """Copy the selected ontology plugin into the vault's ``.a2kay/`` (ADR 0014).

    Returns ``{"copied": [...], "skipped": [...]}`` of relative paths under
    ``.a2kay/``. A synced ``.a2kay/`` is authoritative: files present before this
    run are skipped unless ``force=True``. ``plugin="none"`` installs only the core kinds
    (still writes the marker). ``jobs`` names the bundled job files to ship, by stem
    (``"profile_regen"``); ``None`` ships every one, ``()`` none. A name not bundled is refused.
    """
    unknown = sorted(set(jobs or ()) - set(BOOTSTRAP_JOB_NAMES))
    if unknown:
        msg = f"not a bundled job: {', '.join(unknown)} (bundled: {', '.join(BOOTSTRAP_JOB_NAMES)})"
        raise ValueError(msg)
    chain: list[str] = [] if plugin in (NONE_PLUGIN, [NONE_PLUGIN]) else resolve_plugins(plugin)
    _refuse_duplicate_names()
    _refuse_missing_requires(chain)
    target_ontology = layout.ontology_dir
    target_jobs = layout.jobs_dir
    for d in (target_ontology, target_jobs):
        d.mkdir(parents=True, exist_ok=True)

    # Build dest->src plan across the chain; later plugins override earlier ones. Core
    # kinds come first, for every plugin including `none` (ADR 0037): the vault is then
    # self-describing to a reader that is not a2kay, and a plugin may still override one.
    plan: dict[str, Path] = {}
    for name, plugin_dir in [("core", _bootstrap_root() / "core"), *((name, _plugin_dir(name)) for name in chain)]:
        for yml in sorted((plugin_dir / "ontology").glob("*.yml")):
            plan[f"ontology/{yml.name}"] = yml
        plan.update(_aspect_files(name, plugin_dir))
        # Optional plugin-level ingestion constitution seed (ingestion-constitution): a
        # single vault-root artifact, later-plugin-overrides, skip-if-exists (never
        # clobbers a live, accrued constitution).
        const_seed = plugin_dir / "constitution.md"
        if const_seed.exists():
            plan["constitution.md"] = const_seed
    jobs_src = _bootstrap_root() / "jobs"
    shipped = BOOTSTRAP_JOB_NAMES if jobs is None else tuple(j for j in BOOTSTRAP_JOB_NAMES if j in jobs)
    for job in shipped if chain else ():
        plan[f"jobs/{job}.py"] = jobs_src / f"{job}.py"

    dest_dirs = {"ontology": target_ontology, "jobs": target_jobs, "aspects": layout.aspects_dir}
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

    _write_marker(layout, chain)
    record_shipped(layout, shipped_ontology(chain))
    record_shipped_seeds(layout, shipped_seeds(chain))
    return {"copied": copied, "skipped": skipped}


# --- the shipped-kind ledger ---------------------------------------------------------------
#
# ``init`` refreshes a vault's copy of a shipped kind file only when the vault has not edited it.
# The ledger is how that is told: it holds, per kind file, the digest of the shipped file the vault's
# copy last equalled. A copy whose digest is still the ledger's is a stale shipped file; any other
# differing copy is the owner's edit (or predates the ledger) and is left unless asked for.


def shipped_ontology(chain: Sequence[str]) -> dict[str, Path]:
    """The kind files a plugin chain ships (core first, later plugins override), by file name."""
    shipped: dict[str, Path] = {}
    for plugin_dir in (_bootstrap_root() / "core", *(_plugin_dir(name) for name in chain)):
        shipped.update({yml.name: yml for yml in sorted((plugin_dir / "ontology").glob("*.yml"))})
    return shipped


def kind_digest(path: Path) -> str | None:
    """A digest of a kind file's parsed YAML (comments, key order and flow style do not count); ``None`` if unreadable."""
    try:
        doc = _yaml.load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a file that does not parse is an edit, not a crash
        return None
    return hashlib.sha256(json.dumps(doc, sort_keys=True, default=str).encode()).hexdigest()


#: Concepts the design removed, each as ``(pattern, what it was)``. A file a2kay ships must not teach one
#: (a test holds it to that), and ``init`` names the ones an owner-edited seed still carries.
REMOVED_CONCEPTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<!Y-)\bstatements?\b", re.IGNORECASE), "the removed `statement` concept (a fact is a signal, a judgement a claim)"),
    (re.compile(r"\bcorroborated\b"), "the old strength `corroborated` (the ladder is felt < asserted < reported < documented < measured)"),
    (re.compile(r"\bdropped_file\b|\bstatus: unlinked\b"), "the removed `dropped_file` kind (a file from the drop folder is a `capture`)"),
    (re.compile(r"\bregister(?:_item|s)?\b|\bontology\.register\b"), "`register` (renamed `list`)"),
    (re.compile(r"\bpacks?\b", re.IGNORECASE), "`pack` (renamed `plugin`)"),
    (re.compile(r"^\s*children:", re.MULTILINE), "`children:` (a kind names its `parents:`)"),
    (re.compile(r"decided_by:\s*(?:owner|session)\b"), "`decided_by: owner|session` (`decided_by` links a person)"),
)


def removed_concepts(text: str) -> list[str]:
    """What in ``text`` still teaches a concept the design removed, one line each."""
    return [what for pattern, what in REMOVED_CONCEPTS if pattern.search(text)]


def shipped_seeds(chain: Sequence[str]) -> dict[str, str]:
    """The owner-authored seed files a plugin chain ships, by file name under ``.a2kay/``: the text a fresh vault gets.

    ``constitution.md`` comes from the last plugin in the chain that has one (none: not shipped); ``prompt.md`` is every vault's stub.
    """
    seeds = {"prompt.md": PROMPT_STUB}
    for name in chain:
        seed = _plugin_dir(name) / "constitution.md"
        if seed.exists():
            seeds["constitution.md"] = seed.read_text(encoding="utf-8")
    return seeds


def seed_path(layout: VaultLayout, name: str) -> Path:
    """Where the vault keeps the seed file ``name``."""
    return layout.dot_a2kay / name


def seed_digest(text: str) -> str:
    """A digest of a seed's text, trailing whitespace and line endings ignored."""
    return hashlib.sha256("\n".join(line.rstrip() for line in text.splitlines()).strip().encode()).hexdigest()


def read_ledger(layout: VaultLayout) -> dict[str, str]:
    """The ledger: kind file name to the digest of the shipped file the vault's copy last equalled."""
    try:
        raw = _yaml.load(layout.shipped_ledger.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in cast("dict[Any, Any]", raw).items()} if isinstance(raw, dict) else {}


def record_shipped(layout: VaultLayout, shipped: dict[str, Path]) -> None:
    """Note every vault kind file that equals its shipped file, so a later shipped change can tell it from an edit."""
    _extend_ledger(
        layout,
        {
            name: digest
            for name, src in shipped.items()
            if (dst := layout.ontology_dir / name).is_file() and (digest := kind_digest(src)) is not None and digest == kind_digest(dst)
        },
    )


def record_shipped_seeds(layout: VaultLayout, seeds: dict[str, str]) -> None:
    """Note every seed file (``constitution.md``, ``prompt.md``) that still equals the shipped text, in the same ledger."""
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
    "BOOTSTRAP_JOB_NAMES",
    "DEFAULT_PLUGIN",
    "NONE_PLUGIN",
    "REMOVED_CONCEPTS",
    "install_aspects",
    "install_bootstrap",
    "kind_digest",
    "plugin_kinds",
    "read_ledger",
    "record_shipped",
    "record_shipped_seeds",
    "removed_concepts",
    "resolve_plugin_chain",
    "resolve_plugins",
    "seed_digest",
    "seed_path",
    "shipped_ontology",
    "shipped_seeds",
]
