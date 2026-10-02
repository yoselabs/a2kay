"""``a2kay-migrate convert-v2`` — convert a v1 vault to ontology v2 (ontology-v2-conversion).

The plan comes from :mod:`a2kay.services.migration.ontology_v2`; this module is what makes
it safe on a vault someone lives in:

- refuses while a2kay serves the vault (the stores' write lock is held);
- refuses when a file the plan touches has uncommitted changes, or the index holds staged
  ones, so the conversion commit can never carry the owner's own work;
- validates the vault before and after, so "no new broken link" is a comparison;
- commits only the paths it wrote, moved or deleted, plus the ontology and jobs folders.

The report names real files, so it goes where ``--report`` says — never into a code repo.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from collections import Counter
from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import OwnerConflictError
from a2kay.services.migration import ontology_v2

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models import ValidateVaultReport

_COMMIT_MESSAGE = "convert: ontology v2 (ADR 0043)"


def _git(vault: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(vault), *args], check=True, capture_output=True, text=True).stdout


def _dirty(vault: Path) -> tuple[set[str], bool]:
    """Paths with uncommitted changes, and whether the index holds staged ones."""
    dirty: set[str] = set()
    staged = False
    for line in _git(vault, "status", "--porcelain", "--untracked-files=all").splitlines():
        if not line.strip():
            continue
        if line[0] not in {" ", "?"}:
            staged = True
        path = line[3:].split(" -> ")[-1].strip('"')
        dirty.add(path)
    return dirty, staged


def _doctor(vault: Path, instance: str, config: Path | None) -> ValidateVaultReport:
    components = build_components(instance, vault_root=vault, config_root=config)
    try:
        return asyncio.run(components.graph_router.doctor())
    finally:
        components.close()


def _tally(report: ValidateVaultReport) -> Counter[str]:
    tally: Counter[str] = Counter(f"{r.check} ({r.severity})" for r in report.schema_findings)
    tally["broken_ref"] = len(report.broken_refs)
    return tally


def _blocking(report: ValidateVaultReport) -> set[str]:
    rows = {r.reason for r in report.schema_findings if r.severity == "block" or r.check == "link_target"}
    return rows | {f"{b.source_uri} → {b.link_text}" for b in report.broken_refs}


def _write_report(
    path: Path, plan: ontology_v2.Plan, before: ValidateVaultReport, after: ValidateVaultReport | None, *, applied: bool
) -> None:
    lines = ["# Ontology v2 conversion", "", f"Mode: {'applied' if applied else 'dry run'}", "", "## Counts", ""]
    lines += [f"- {k}: {v}" for k, v in sorted(plan.counts.items()) if v]
    lines += ["", f"## Blockers ({len(plan.blockers)})", "", *(f"- {b}" for b in plan.blockers)]
    lines += ["", f"## Fallbacks used ({len(plan.notes)})", "", *(f"- {n}" for n in plan.notes)]
    lines += ["", "## Validation before", "", *(f"- {k}: {v}" for k, v in sorted(_tally(before).items()))]
    if after is not None:
        lines += ["", "## Validation after", "", *(f"- {k}: {v}" for k, v in sorted(_tally(after).items()))]
        new = sorted(_blocking(after) - _blocking(before))
        lines += ["", f"## New blocking, link_target or broken-link findings ({len(new)})", "", *(f"- {n}" for n in new)]
    lines += ["", f"## Files ({len(plan.touched())})", "", *(f"- {p}" for p in sorted(plan.touched()))]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def convert_v2(vault: Path, *, instance: str, config: Path | None, report: Path, apply: bool) -> int:
    layout = VaultLayout.resolve(instance, vault, config)
    # Opening the vault's stores is the lock check: a served vault holds them.
    try:
        before = _doctor(vault, instance, config)
    except OwnerConflictError as exc:
        print(f"a2kay-migrate: {exc} — stop serving the vault first", file=sys.stderr)
        return 1

    plan = ontology_v2.plan(vault)
    dirty, staged = _dirty(vault)
    plan.blockers.extend(f"{p}: has uncommitted changes — commit or stash it first" for p in sorted(dirty & plan.touched()))
    if staged:
        plan.blockers.append("the git index holds staged changes — commit or unstage them first")

    if not apply or plan.blockers:
        _write_report(report, plan, before, None, applied=False)
        verdict = "blocked" if plan.blockers else "ready"
        print(f"dry run: {sum(plan.counts.values())} changes, {len(plan.blockers)} blocker(s), {verdict}; report: {report}")
        return 1 if (apply and plan.blockers) else 0

    touched = ontology_v2.apply(vault, plan, ontology_dir=layout.ontology_dir, jobs_dir=layout.jobs_dir)
    tracked = set(_git(vault, "ls-files").splitlines())
    paths = [p for p in touched if (vault / p).exists() or p in tracked or any(t.startswith(f"{p}/") for t in tracked)]
    paths += [str(layout.ontology_dir.relative_to(vault)), str(layout.jobs_dir.relative_to(vault))]
    _git(vault, "add", "-A", "--", *paths)
    _git(vault, "commit", "-q", "-m", _COMMIT_MESSAGE)
    after = _doctor(vault, instance, config)
    _write_report(report, plan, before, after, applied=True)
    new = _blocking(after) - _blocking(before)
    print(f"applied: {len(touched)} paths in one commit; {len(new)} new blocking finding(s); report: {report}")
    return 1 if new else 0


__all__ = ["convert_v2"]
