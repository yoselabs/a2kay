"""``a2kay-migrate lift``: the content lift, a report until one step is applied (content-homes D4).

The dry run never builds the server components: it takes no owner lock, opens no derived
store and writes no file but the report. It reads the vault's files and ontology, the K
tree, and the K git log. ``--apply --step <step>`` opens the vault as its owner and writes
that one step through the entity verbs (the vault's validation applies) as one commit, then
puts each entity's ``updated`` back and restores ``created`` with the store's restamp.

The report names refs and field names, never values: it is written where ``--report`` says,
which must be outside a code repository.
"""

from __future__ import annotations

import asyncio
import sys
from typing import TYPE_CHECKING

from a2kay.app import build_components
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import A2KayError, NotAVaultError, OwnerConflictError
from a2kay.core.uri import parse_anchor
from a2kay.services.migration import lift
from a2kay.services.migration.k_history import read_history
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _write(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _summary(plan: lift.LiftPlan) -> str:
    return "; ".join(f"{name} {len(plan.steps[name].changes)}" for name in lift.STEPS)


def lift_command(
    vault: Path, *, instance: str, config: Path | None, source: Path, report: Path, apply: bool = False, step: str | None = None
) -> int:
    if apply:
        assert step is not None  # noqa: S101 — the parser requires --step with --apply
        return _apply_command(vault, instance=instance, config=config, source=source, report=report, step=step)
    layout = VaultLayout.resolve(instance, vault, config)
    if not layout.is_vault():
        print(f"a2kay-migrate: not a knowledge base: {layout.vault_root}", file=sys.stderr)
        return 1
    ontology = OntologyStore.for_layout(layout)
    ontology.load()
    plan = lift.plan(layout.vault_root, ontology.schemas, source, read_history(source))
    _write(report, lift.render(plan))
    print(f"would change: {_summary(plan)}; report: {report}")
    return 0


def _apply_command(vault: Path, *, instance: str, config: Path | None, source: Path, report: Path, step: str) -> int:
    try:
        components = build_components(instance, vault_root=vault, config_root=config)
    except (NotAVaultError, OwnerConflictError) as exc:
        print(f"a2kay-migrate: {exc}", file=sys.stderr)
        return 1
    try:
        plan = lift.plan(components.layout.vault_root, components.ontology.schemas, source, read_history(source))
        _write(report, lift.render(plan, applied=step))
        if step in plan.blocked:
            print(f"a2kay-migrate: refusing to apply {step}: {plan.blocked[step]}", file=sys.stderr)
            return 1
        failed = asyncio.run(_apply(components, plan.steps[step]))
    finally:
        components.close()
    changes = plan.steps[step].changes
    print(f"applied {step}: {len(changes) - len(failed)} written, {len(failed)} refused; report: {report}")
    for ref, code in failed:
        print(f"  refused {ref}: {code}", file=sys.stderr)
    return 1 if failed else 0


async def _apply(components: Components, step: lift.Step) -> list[tuple[str, str]]:
    """One commit for the step. Each change goes through ``entity.update``; then the
    ``updated`` the update moved is put back and ``created`` restored (D2)."""
    failed: list[tuple[str, str]] = []
    store = components.entity_store
    async with components.write_scope.batch(f"migration: content lift, {step.name}", principal="cli"):
        for change in step.changes:
            ref = parse_anchor(change.ref)
            before = store.get(ref).meta
            prior = before.updated if before is not None else None
            if change.set or change.body is not None:
                code = await _update(components, change)
                if code is not None:
                    failed.append((change.ref, code))
                    continue
            store.restamp(ref, created=change.created, updated=prior)
    return failed


async def _update(components: Components, change: lift.Change, attempts: int = 3) -> str | None:
    """Write one change; the error code when it is refused, else ``None``.

    A step's earlier writes can re-touch a later entity while the loop awaits (a retitled
    target's link labels are resynced in the files that link it), so a version read just
    before the update can already be stale: a ``version_conflict`` re-reads and retries.
    """
    code: str | None = None
    for _ in range(attempts):
        current = await components.entity_router.read(ref=change.ref)
        try:
            await components.entity_router.update(ref=change.ref, version=current.meta.version, fields=change.set or None, body=change.body)
        except A2KayError as exc:
            code = exc.code
            if code != "version_conflict":
                return code
            continue
        return None
    return code


__all__ = ["lift_command"]
