"""Write a plan: the rewritten texts first, then the moves top-down, then the retired ids."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.services.files.placement import EntityPlacement, write_retired

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType
    from a2kay.services.files.reid.model import ReidPlan
from a2kay.services.files.reid_place import substitute


def apply_reid(vault: Path, plan: ReidPlan, schemas: Mapping[str, EntityType]) -> None:
    """Write ``plan``: the rewritten texts first, then the moves top-down, then the retired ids."""
    for rel, text in plan.texts.items():
        write(vault / rel, text)
    done: list[tuple[str, str]] = []
    for old_key, old_rel, new_rel, _new_key in sorted(plan.entities, key=lambda e: e[1].count("/")):
        schema = schemas[old_key.split("/", 1)[0]]
        src = substitute(done, old_rel)
        EntityPlacement.relocate(schema, vault / src, vault / new_rel)
        if schema.placement.is_container:
            done.append((old_rel.rsplit("/", 1)[0], new_rel.rsplit("/", 1)[0]))
            landed = f"{new_rel.rsplit('/', 1)[0]}/{src.rsplit('/', 1)[1]}"
            if landed != new_rel and (vault / landed).is_file():
                (vault / landed).replace(vault / new_rel)
        else:
            done.append((old_rel, new_rel))
    for move in plan.moves:
        if move.what == "attachments":
            src_dir, dst_dir = vault / substitute(done, move.old), vault / move.new
            if src_dir.is_dir() and src_dir != dst_dir:
                dst_dir.parent.mkdir(parents=True, exist_ok=True)
                src_dir.replace(dst_dir)
    if plan.retired is not None:
        write_retired(vault, plan.retired)
    os.sync()  # one flush for the whole pass; a fsync per file made thousands of files take minutes


def write(path: Path, text: str) -> None:
    """``text`` over ``path`` by temp file and rename, bytes exactly as given (line endings kept)."""
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
