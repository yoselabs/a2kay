from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ruamel.yaml import YAMLError

from evals.filing.measure.logs import _WIKILINK, _YAML

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class Entity:
    path: str
    type: str
    id: str
    title: str
    fm: dict[str, object]
    body: str

    @property
    def ref(self) -> str:
        return f"{self.type}/{self.id}"

    def links(self, name: str) -> list[str]:
        return refs_of(self.fm.get(name))

    def listed(self, name: str) -> list[object]:
        value = self.fm.get(name)
        return value if isinstance(value, list) else []


def refs_of(value: object) -> list[str]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    out: list[str] = []
    for item in items:
        text = str(item)
        found = _WIKILINK.findall(text)
        out.extend(found or [text.strip()])
    return out


def split_frontmatter(text: str) -> tuple[dict[str, object], str] | None:
    if not text.startswith("---\n"):
        return None
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        head, sep, body = text[4:].partition("\n---")
        if not sep:
            return None
    try:
        fm = _YAML.load(head)
    except YAMLError:
        return None
    return (fm, body.lstrip("\n")) if isinstance(fm, dict) else None


def entity_id(fm: dict[str, object], stem: str) -> str:
    if fm.get("id") not in (None, ""):
        return str(fm["id"])
    number = None if fm.get("type") == "conversation" else re.match(r"(\d+)-(?!\d)", stem)
    return str(int(number.group(1))) if number else stem


def read_entities(vault: Path) -> dict[str, Entity]:
    found: dict[str, Entity] = {}
    for path in sorted(vault.rglob("*.md")):
        rel = path.relative_to(vault).as_posix()
        if rel.startswith((".a2kay/", ".git/")):
            continue
        parsed = split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
        if parsed and "type" in parsed[0]:
            fm, body = parsed
            found[rel] = Entity(rel, str(fm["type"]), entity_id(fm, path.stem), str(fm.get("title", "")), fm, body)
    return found


def hash_tree(vault: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for path in sorted(vault.rglob("*.md")):
        rel = path.relative_to(vault).as_posix()
        if not rel.startswith((".a2kay/", ".git/")):
            out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def parent_project(entity: Entity) -> str | None:
    match = re.match(r"(Projects|Researches)/([^/]+)/", entity.path)
    if not match:
        return None
    return f"{'project' if match.group(1) == 'Projects' else 'research'}/{match.group(2)}"


def norm(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


def has_provenance(entity: Entity) -> bool:
    return any(entity.fm.get(k) for k in ("derived_from", "source_lost", "evidence"))
