"""First-run bootstrap installer (pack-aware).

On instance init we copy a selected **ontology pack** into the vault's portable
``.a2kay/ontology/`` (ADR 0014) so the config travels with the vault.
A pack is a self-contained bundle under ``bootstrap/packs/<name>/`` with a
``pack.yml`` manifest (``name``, ``description``, optional ``extends``, ``kinds``),
and an ``ontology/`` dir of one ``*.yml`` per kind. Packs
layer: ``k`` ``extends: kernel`` so a same-named kind in ``k`` overrides the
kernel's and new kinds are added.

Pack selection:
- ``kernel`` (default) — the neutral, universal starter ontology.
- ``k`` — Robin's flavor, layered over the kernel.
- ``none`` — clean-slate: install zero kinds; the user builds ontology via
  ``ontology.register``.

The installer is idempotent: files that existed **before** this install run are
NOT overwritten by default (a synced ``.a2kay/`` is authoritative). Within a
single run, a later pack in the chain overrides an earlier one. Use ``force=True``
to refresh the pack.
"""

from __future__ import annotations

import io
import shutil
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ruamel.yaml import YAML

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.layout import VaultLayout

# The clean-slate sentinel: install no kinds.
NONE_PACK = "none"
DEFAULT_PACK = "kernel"

# Marker schema version (bump if the marker layout changes).
_MARKER_VERSION = 1

# Jobs shipped into a fresh vault's jobs dir (ADR 0016 / ADR 0024). Present on
# install (any non-``none`` pack), but inert until the vault is trusted for jobs
# (the trust gate). Shared across packs — not pack-specific.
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


def _pack_dir(pack: str) -> Path:
    return _bootstrap_root() / "packs" / pack


def _load_manifest(pack: str) -> dict[str, Any]:
    manifest_path = _pack_dir(pack) / "pack.yml"
    if not manifest_path.exists():
        msg = f"unknown ontology pack: {pack!r} (no {manifest_path})"
        raise ValueError(msg)
    return _yaml.load(manifest_path.read_text(encoding="utf-8")) or {}


def resolve_pack_chain(pack: str) -> list[str]:
    """Resolve a pack's ``extends`` chain, base-first, ending with ``pack``.

    Cycles and missing packs raise. ``none`` is not a real pack and must be
    handled by the caller before calling this.
    """
    chain: list[str] = []
    seen: set[str] = set()
    current: str | None = pack
    while current is not None:
        if current in seen:
            msg = f"cyclic pack extends chain at {current!r}"
            raise ValueError(msg)
        seen.add(current)
        manifest = _load_manifest(current)
        chain.append(current)
        current = manifest.get("extends")
    chain.reverse()  # base-first so later packs override earlier ones
    return chain


def pack_kinds(pack: str) -> list[str]:
    """The resolved kind names a pack installs (bases merged, later wins)."""
    if pack == NONE_PACK:
        return []
    names: list[str] = []
    for name in resolve_pack_chain(pack):
        for kind in _load_manifest(name).get("kinds", []):
            if kind not in names:
                names.append(kind)
    return names


def _write_marker(layout: VaultLayout, installed: list[str]) -> None:
    """Record which kinds this vault has, through the emitter rather than by hand.

    This used to build the YAML by string concatenation, which is fine until a name
    is not a plain word: a kind containing ``:`` or starting with ``-`` produced a
    file that is not YAML, and the marker is read back with ``YAML(typ="safe")``.
    Kind names come from a pack manifest, which a vault can supply.
    """
    buf = io.StringIO()
    _yaml.dump({"version": _MARKER_VERSION, "installed": list(installed)}, buf)
    layout.pack_marker.write_text(buf.getvalue(), encoding="utf-8")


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
    pack: str = DEFAULT_PACK,
    force: bool = False,
    jobs: Collection[str] | None = None,
) -> dict[str, list[str]]:
    """Copy the selected ontology pack into the vault's ``.a2kay/`` (ADR 0014).

    Returns ``{"copied": [...], "skipped": [...]}`` of relative paths under
    ``.a2kay/``. A synced ``.a2kay/`` is authoritative: files present before this
    run are skipped unless ``force=True``. ``pack="none"`` installs only the core kinds
    (still writes the marker). ``jobs`` names the bundled job files to ship, by stem
    (``"profile_regen"``); ``None`` ships every one, ``()`` none. A name not bundled is refused.
    """
    unknown = sorted(set(jobs or ()) - set(BOOTSTRAP_JOB_NAMES))
    if unknown:
        msg = f"not a bundled job: {', '.join(unknown)} (bundled: {', '.join(BOOTSTRAP_JOB_NAMES)})"
        raise ValueError(msg)
    target_ontology = layout.ontology_dir
    target_jobs = layout.jobs_dir
    for d in (target_ontology, target_jobs):
        d.mkdir(parents=True, exist_ok=True)

    chain: list[str] = [] if pack == NONE_PACK else resolve_pack_chain(pack)

    # Build dest->src plan across the chain; later packs override earlier ones. Core
    # kinds come first, for every pack including `none` (ADR 0037): the vault is then
    # self-describing to a reader that is not a2kay, and a pack may still override one.
    plan: dict[str, Path] = {}
    for pack_dir in [_bootstrap_root() / "core", *(_pack_dir(name) for name in chain)]:
        for yml in sorted((pack_dir / "ontology").glob("*.yml")):
            plan[f"ontology/{yml.name}"] = yml
        # Optional pack-level ingestion constitution seed (ingestion-constitution): a
        # single vault-root artifact, later-pack-overrides, skip-if-exists (never
        # clobbers a live, accrued constitution).
        const_seed = pack_dir / "constitution.md"
        if const_seed.exists():
            plan["constitution.md"] = const_seed
    jobs_src = _bootstrap_root() / "jobs"
    shipped = BOOTSTRAP_JOB_NAMES if jobs is None else tuple(j for j in BOOTSTRAP_JOB_NAMES if j in jobs)
    for job in shipped if chain else ():
        plan[f"jobs/{job}.py"] = jobs_src / f"{job}.py"

    dest_dirs = {"ontology": target_ontology, "jobs": target_jobs}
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
    return {"copied": copied, "skipped": skipped}


__all__ = [
    "BOOTSTRAP_JOB_NAMES",
    "DEFAULT_PACK",
    "NONE_PACK",
    "install_bootstrap",
    "pack_kinds",
    "resolve_pack_chain",
]
