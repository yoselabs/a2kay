"""First-run bootstrap installer.

On instance init we copy the package's bootstrapped ontology + templates into
the vault's portable ``.a2kay/{ontology,templates}/`` (ADR 0014) so the config
travels with the vault. The package version is authoritative; user overrides
sit on top.

The installer is idempotent: existing files are NOT overwritten by default.
Use ``force=True`` to refresh the bootstrap pack (rare; the supported path is
``ontology.update(type=...)``).
"""

from __future__ import annotations

import shutil
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout

BOOTSTRAP_TYPE_NAMES: tuple[str, ...] = (
    "note",
    "project",
    "research",
    "adr",
    "scoping_doc",
    "timeline",
    "raw_signal",
    "artifact",
    "person",
    "profile",
)

# Jobs shipped into a fresh vault's jobs dir (ADR 0016 / ADR 0024). Present on
# install, but inert until the vault is trusted for jobs (the trust gate).
BOOTSTRAP_JOB_NAMES: tuple[str, ...] = ("profile_regen", "intro_regen")


def _bootstrap_root() -> Path:
    """Return the package's bootstrap directory as a Path."""
    return Path(str(files("a2kay.bootstrap")))


def install_bootstrap(
    layout: VaultLayout,
    *,
    force: bool = False,
) -> dict[str, list[str]]:
    """Copy bundled ontology + templates into the vault's ``.a2kay/`` (ADR 0014).

    Returns a dict of ``{"copied": [...], "skipped": [...]}`` listing
    relative paths under ``.a2kay/``. A synced ``.a2kay/`` is authoritative:
    pre-existing files are skipped unless ``force=True``.
    """
    target_ontology = layout.ontology_dir
    target_templates = layout.templates_dir
    target_ontology.mkdir(parents=True, exist_ok=True)
    target_templates.mkdir(parents=True, exist_ok=True)

    src = _bootstrap_root()
    copied: list[str] = []
    skipped: list[str] = []

    for entity_type in BOOTSTRAP_TYPE_NAMES:
        yaml_src = src / "ontology" / f"{entity_type}.yml"
        yaml_dst = target_ontology / f"{entity_type}.yml"
        if yaml_dst.exists() and not force:
            skipped.append(f"ontology/{entity_type}.yml")
        else:
            shutil.copyfile(yaml_src, yaml_dst)
            copied.append(f"ontology/{entity_type}.yml")

        tpl_src = src / "templates" / f"{entity_type}.md"
        tpl_dst = target_templates / f"{entity_type}.md"
        if tpl_dst.exists() and not force:
            skipped.append(f"templates/{entity_type}.md")
        else:
            shutil.copyfile(tpl_src, tpl_dst)
            copied.append(f"templates/{entity_type}.md")

    target_jobs = layout.jobs_dir
    target_jobs.mkdir(parents=True, exist_ok=True)
    for job in BOOTSTRAP_JOB_NAMES:
        job_src = src / "jobs" / f"{job}.py"
        job_dst = target_jobs / f"{job}.py"
        if job_dst.exists() and not force:
            skipped.append(f"jobs/{job}.py")
        else:
            shutil.copyfile(job_src, job_dst)
            copied.append(f"jobs/{job}.py")

    return {"copied": copied, "skipped": skipped}


__all__ = ["BOOTSTRAP_JOB_NAMES", "BOOTSTRAP_TYPE_NAMES", "install_bootstrap"]
