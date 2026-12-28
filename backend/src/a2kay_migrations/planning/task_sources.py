from __future__ import annotations

import re
from typing import TYPE_CHECKING

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay_migrations.kind_rename import listed, notes, read

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_TASK = re.compile(r"^type:[ \t]*['\"]?task['\"]?[ \t]*$", re.MULTILINE)
_BLOCK = r"[^\n]*\n?(?:(?:[ \t]+[^\n]*|-[^\n]*)\n?)*"
_SOURCES = re.compile(r"^sources:" + _BLOCK, re.MULTILINE)
_DERIVED = re.compile(r"^derived_from:" + _BLOCK, re.MULTILINE)
_YAML = YAML(typ="safe")


def _links(front: str, key: str) -> list[str] | None:
    try:
        loaded = _YAML.load(front)
    except YAMLError:
        return None
    held = loaded.get(key) if isinstance(loaded, dict) else None
    items: list[object] = list(held) if isinstance(held, list) else ([held] if isinstance(held, str) else [])
    return [text for n in items if (text := str(n).strip())]


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _target(link: str) -> str:
    return link.removeprefix("[[").removesuffix("]]").split("|", 1)[0].strip()


def _moved(front: str) -> str | None:
    if _SOURCES.search(front) is None:
        return None
    sources, derived = _links(front, "sources"), _links(front, "derived_from")
    if sources is None or derived is None:
        return None
    merged = list(derived)
    seen = {_target(item) for item in derived}
    for item in sources:
        if _target(item) not in seen:
            seen.add(_target(item))
            merged.append(item)
    block = "derived_from:\n" + "".join(f"  - {_quote(item)}\n" for item in merged) if merged else ""
    if _DERIVED.search(front):
        head = _SOURCES.sub("", front, count=1)
        return _DERIVED.sub(lambda _m: block, head, count=1).rstrip("\n")
    return _SOURCES.sub(lambda _m: block, front, count=1).rstrip("\n")


def migrate_task_sources(layout: VaultLayout, say: Callable[[str], None]) -> None:
    changed: list[Path] = []
    for path in notes(layout.vault_root):
        text = read(path)
        if text is None or (front := _FRONT.match(text)) is None or _TASK.search(front.group(2)) is None:
            continue
        if (head := _moved(front.group(2))) is None:
            continue
        atomic_write_text(path, front.group(1) + head + text[front.end(2) :])
        changed.append(path)
    if changed:
        say(f"task.sources moved into derived_from on {len(changed)} task(s), sources is retired: {listed(layout.vault_root, changed)}")
