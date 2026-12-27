"""One pass over the vault: every note's text and every entity found, each file read once."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, cast

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault import vault_paths
from a2kay.vaultfiles.identity import identify

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.schema import EntityType
from a2kay.services.files.reid.model import Found, Vault

FRONT = re.compile(r"\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


SAFE = YAML(typ="safe")


def _front_text(text: str) -> str:
    """The YAML between the opening and closing fence, or empty when the note has none."""
    match = FRONT.match(text)
    if match is None:
        return ""
    return match.group(0).split("\n", 1)[1].rsplit("\n---", 1)[0]


def scan(vault: Path, schemas: Mapping[str, EntityType]) -> Vault:
    """Every note's text and every entity found, each file read once."""
    seen = Vault(root=vault, schemas=schemas, texts={}, found={})
    for folder, dirs, names in os.walk(vault):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in names:
            if not name.endswith(".md"):
                continue
            path = Path(folder) / name
            rel = path.relative_to(vault).as_posix()
            try:
                with path.open(encoding="utf-8", newline="") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError):
                continue
            seen.texts[rel] = text
            entity = _entity_in(rel, text, schemas) if vault_paths.is_indexable(rel) else None
            if entity is not None:
                seen.found[f"{entity.type}/{entity.id}"] = entity
    return seen


def _entity_in(rel: str, text: str, schemas: Mapping[str, EntityType]) -> Found | None:
    front_text = _front_text(text)
    front: dict[str, object] = {}
    if front_text.strip():
        try:
            loaded = SAFE.load(front_text)
        except YAMLError:
            loaded = None
        front = cast("dict[str, object]", loaded) if isinstance(loaded, dict) else {}
    try:
        who = identify(rel, front, schemas)
    except InvalidArgumentError:
        return None
    if who is None:
        return None
    title, aliases = front.get("title"), front.get("aliases")
    return Found(
        rel=rel,
        type=who.type,
        id=who.id,
        captures=who.captures,
        title=title if isinstance(title, str) else None,
        has_fm_id="id" in front,
        aliases=[str(a) for a in cast("list[object]", aliases)] if isinstance(aliases, list) else [],
    )
