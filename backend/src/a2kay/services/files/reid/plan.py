"""The plan: read the vault, decide each pair, refuse together, write nothing."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import EntityURI
from a2kay.services.files.placement import read_retired, retire_id

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType
from a2kay.services.files.reid.model import ReidPlan, Vault
from a2kay.services.files.reid.rewrite import rewrite
from a2kay.services.files.reid.scan import scan
from a2kay.services.files.reid_place import place

# --- plan -------------------------------------------------------------------


def plan_reid(vault: Path, schemas: Mapping[str, EntityType], pairs: Mapping[str, str]) -> ReidPlan:
    """The rename of every ``type/old: type/new`` in ``pairs``, or an ``InvalidArgumentError`` naming every refusal.

    Reads each note once and writes nothing. All refusals are raised together, before anything
    could change: a bad id grammar, a type change, an unknown or missing entity, a new id that is
    live or retired, two pairs to one id, two files at one path.
    """
    problems: list[str] = []
    wanted = parse_pairs(pairs, schemas, problems)
    seen = scan(vault, schemas)
    retired = read_retired(vault)
    plan = ReidPlan()
    for pair in wanted:
        decide(plan, seen, retired, pair, problems)
    problems += duplicates(plan.renames)
    if problems:
        raise refused(problems)
    if not plan.renames:
        return plan
    rewrite(seen, plan, problems)
    place(seen, plan, problems)
    retire(plan, schemas, retired)
    if problems:
        raise refused(problems)
    return plan


def decide(
    plan: ReidPlan,
    seen: Vault,
    retired: Mapping[str, int | list[str]],
    pair: tuple[EntityURI, EntityURI],
    problems: list[str],
) -> None:
    """Sort one pair: to rename, already done by an earlier run, or refused."""
    old, new = pair
    old_key, new_key = f"{old.type}/{old.id}", f"{new.type}/{new.id}"
    if old_key == new_key:
        return
    if old_key not in seen.found:
        if new_key in seen.found:
            plan.done.append(f"{old_key} -> {new_key}")
        else:
            problems.append(f"{old_key}: no such entity in the vault")
    elif new_key in seen.found:
        problems.append(f"{new_key}: already a live entity, cannot become the id of {old_key}")
    elif isinstance(held := retired.get(new.type), list) and new.id in held:
        problems.append(f"{new_key}: a retired id (a deleted or renamed entity held it), cannot be given out again")
    else:
        plan.renames[old_key] = new_key


def refused(problems: list[str]) -> InvalidArgumentError:
    msg = "reid refused, nothing changed: " + "; ".join(problems)
    return InvalidArgumentError(msg, details={"argument": "map", "problems": problems})


def parse_pairs(pairs: Mapping[str, str], schemas: Mapping[str, EntityType], problems: list[str]) -> list[tuple[EntityURI, EntityURI]]:
    out: list[tuple[EntityURI, EntityURI]] = []
    seen_old: set[str] = set()
    for old_text, new_text in pairs.items():
        try:
            old, new = _anchor(old_text), _anchor(new_text)
        except InvalidArgumentError:
            problems.append(f"{old_text} -> {new_text}: not a type/id pair in the id grammar (letters, digits, '.', '_', '-')")
            continue
        if old.type != new.type:
            problems.append(f"{old_text} -> {new_text}: a rename keeps the kind (retyping is not supported)")
        elif old.type not in schemas:
            problems.append(f"{old_text}: no such kind {old.type!r}")
        elif f"{old.type}/{old.id}" in seen_old:
            problems.append(f"{old_text}: named twice")
        else:
            seen_old.add(f"{old.type}/{old.id}")
            out.append((old, new))
    return out


def _anchor(text: str) -> EntityURI:
    type_, sep, id_ = text.strip().partition("/")
    if not sep:
        raise InvalidArgumentError(text)
    return EntityURI(type=type_, id=id_)


def duplicates(renames: Mapping[str, str]) -> list[str]:
    taken: dict[str, str] = {}
    out: list[str] = []
    for old, new in renames.items():
        if new in taken:
            out.append(f"{new}: the target of both {taken[new]} and {old}")
        taken[new] = old
    return out


def retire(plan: ReidPlan, schemas: Mapping[str, EntityType], retired: dict[str, int | list[str]]) -> None:
    changed = False
    for old in plan.renames:
        type_, _, id_ = old.partition("/")
        changed |= retire_id(retired, type_, id_, numeric=schemas[type_].id.type == "number")
    plan.retired = retired if changed else None
