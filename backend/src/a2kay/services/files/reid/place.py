"""Where the renamed files go: the new paths, the moves, the frontmatter edits."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.core.files import frontmatter_io
from a2kay.core.files.file_pattern import PatternError
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault.attachments import attachments_dir
from a2kay.services.files.placement import EntityPlacement
from a2kay.vaultfiles.identity import identify

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType
from a2kay.services.files.reid.model import Found, Move, ReidPlan, Vault


def place(seen: Vault, plan: ReidPlan, problems: list[str]) -> None:
    """The new path of every renamed entity, the moves to get there, and the frontmatter edits."""
    folder_moves: list[tuple[str, str]] = []
    new_paths: dict[str, str] = {}
    for old_key, new_key in sorted(plan.renames.items(), key=lambda pair: seen.found[pair[0]].rel.count("/")):
        entity = seen.found[old_key]
        schema = seen.schemas[entity.type]
        try:
            new_rel = schema.placement.path_for(_args_for(entity, schema, new_key, folder_moves))
        except PatternError as exc:
            problems.append(f"{new_key}: {schema.name} is placed at {schema.placement.pattern}; {exc}")
            continue
        new_paths[old_key] = new_rel
        _record_moves(seen.root, plan, (entity, schema), new_rel, folder_moves)
        plan.entities.append((old_key, entity.rel, new_rel, new_key))
    _check_paths(seen, folder_moves, new_paths, problems)
    _edit_entities(seen, plan, new_paths)


def _args_for(entity: Found, schema: EntityType, new_key: str, folder_moves: list[tuple[str, str]]) -> dict[str, object]:
    """The placeholders the renamed entity's file name is built from (as a create would build them)."""
    parent = entity.captures.get("parent_path")
    args = EntityPlacement.fill_args(
        schema,
        id_=new_key.split("/", 1)[1],
        title=entity.title,
        parent_path=None if parent is None else substitute(folder_moves, parent),
    )
    # A month folder fixed at create (ADR 0055) stays the one the file is in; a dated id names its own.
    for key in ("yyyy", "mm"):
        if key in entity.captures:
            args.setdefault(key, entity.captures[key])
    return args


def _record_moves(
    vault: Path,
    plan: ReidPlan,
    who: tuple[Found, EntityType],
    new_rel: str,
    folder_moves: list[tuple[str, str]],
) -> None:
    """What moves for one rename: its folder (a container, children and all), or its file and attachments folder."""
    entity, schema = who
    old_dir, old_name = entity.rel.rsplit("/", 1)
    new_dir, new_name = new_rel.rsplit("/", 1)
    if schema.placement.is_container:
        if old_dir != new_dir:
            folder_moves.append((old_dir, new_dir))
            plan.moves.append(Move(old_dir, new_dir, "folder"))
        if old_name != new_name:
            plan.moves.append(Move(entity.rel, new_rel))
        return
    if entity.rel != new_rel:
        plan.moves.append(Move(entity.rel, new_rel))
    old_att, new_att = attachments_dir(vault / entity.rel), attachments_dir(vault / new_rel)
    if old_att.is_dir() and old_att != new_att:
        plan.moves.append(Move(old_att.relative_to(vault).as_posix(), new_att.relative_to(vault).as_posix(), "attachments"))


def substitute(moves: list[tuple[str, str]], path: str) -> str:
    """``path`` with the longest moved folder it sits in replaced by where that folder went."""
    best = ""
    for old, _new in moves:
        if (path == old or path.startswith(old + "/")) and len(old) > len(best):
            best = old
    if not best:
        return path
    return next(new for old, new in moves if old == best) + path[len(best) :]


def _check_paths(seen: Vault, folder_moves: list[tuple[str, str]], new_paths: Mapping[str, str], problems: list[str]) -> None:
    """Refuse two notes ending at one path."""
    renamed_at = {seen.found[old].rel: rel for old, rel in new_paths.items()}
    finals: dict[str, str] = {}
    for rel in seen.texts:
        final = renamed_at.get(rel) or substitute(folder_moves, rel)
        if final in finals:
            problems.append(f"{final}: both {finals[final]} and {rel} would end up here")
        finals[final] = rel


def _edit_entities(seen: Vault, plan: ReidPlan, new_paths: Mapping[str, str]) -> None:
    """The frontmatter of each renamed entity: its ``id``, and the old id as an alias when a note links it bare."""
    for old_key, new_key in plan.renames.items():
        entity = seen.found[old_key]
        text = plan.texts.get(entity.rel, seen.texts[entity.rel])
        new_id = new_key.split("/", 1)[1]
        new_rel = new_paths.get(old_key)
        carried = new_rel is not None and _identified(new_rel, seen.schemas) == (entity.type, new_id)
        alias = next(iter(plan.aliases.get(new_key, [])), None)
        if alias in entity.aliases:
            alias = None
        if entity.has_fm_id or not carried or alias is not None:
            edited = _edit_front(text, new_id, set_id=entity.has_fm_id or not carried, alias=alias)
            if edited != text:
                plan.texts[entity.rel] = edited
                plan.rewrites.setdefault(entity.rel, 0)


def _identified(rel: str, schemas: Mapping[str, EntityType]) -> tuple[str, str] | None:
    try:
        who = identify(rel, {}, schemas)
    except InvalidArgumentError:
        return None
    return None if who is None else (who.type, who.id)


def _edit_front(text: str, new_id: str, *, set_id: bool, alias: str | None) -> str:
    doc = frontmatter_io.parse(text)
    front = doc.frontmatter
    if set_id:
        front["id"] = int(new_id) if isinstance(front.get("id"), int) and new_id.isdigit() else new_id
    if alias is not None:
        aliases = front.get("aliases")
        if isinstance(aliases, list):
            cast("list[object]", aliases).append(alias)
        else:
            front["aliases"] = [alias]
    return frontmatter_io.dump(doc)
