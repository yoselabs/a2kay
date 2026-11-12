"""The stage step of ``a2kay migrate`` (ADR 0083, vault format 11).

``stage`` is a kind now and ``project.stages`` (a list of names) is gone. For each project holding the list, each name
becomes a stage entity under it, in the list's order (its handle is the order), the pages that said ``stage: <name>`` link the
entity, and the list is dropped from the project. A page belongs to the project it sits under, or names it in
``projects``; a name that no stage of that project has is reported and left as it is. Only the lines a step names are edited,
and a second run finds nothing to do (no ``stages`` list left). The stages carry no dates, so nothing is placed by date:
the owner dates them and the doctor then advises on pages outside their range.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.slug import word_slugify
from a2kay_migrations.kind_rename import notes, read

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_TYPE = re.compile(r"^type:[ \t]*['\"]?(\w+)['\"]?[ \t]*$", re.MULTILINE)
_STAGES = re.compile(r"^stages:[^\n]*\n?(?:(?:[ \t]+[^\n]*|-[^\n]*)\n?)*", re.MULTILINE)
_STAGE_LINE = re.compile(r"^(stage:[ \t]*)(.*?)[ \t]*$", re.MULTILINE)
_STAGE_FILE = re.compile(r"(\d+)-[^/]*\.md$")
_YAML = YAML(typ="safe")


def _front(text: str | None) -> re.Match[str] | None:
    return _FRONT.match(text) if text is not None else None


def _kind(front: re.Match[str]) -> str:
    found = _TYPE.search(front.group(2))
    return found.group(1) if found else ""


def _names(front: str) -> list[str]:
    try:
        loaded = _YAML.load(front)
    except YAMLError:
        return []
    stages = loaded.get("stages") if isinstance(loaded, dict) else None
    items: list[object] = list(stages) if isinstance(stages, list) else []
    names = [text for n in items if (text := str(n).strip())]
    return list(dict.fromkeys(names))


def _highest_stage(root: Path) -> int:
    found = (_STAGE_FILE.search(p.name) for p in (root).glob("Projects/*/stages/*.md"))
    return max((int(m.group(1)) for m in found if m), default=0)


def _handle(file: Path) -> int:
    found = re.search(r"^handle:[ \t]*(\d+)", read(file) or "", re.MULTILINE)
    return int(found.group(1)) if found else 0


def _unquote(value: str) -> str:
    return value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"" else value


def migrate_stages(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Make stage entities from each project's ``stages`` list, link the pages that name one, and say what it did."""
    root = layout.vault_root
    next_id = _highest_stage(root) + 1
    made: dict[str, dict[str, tuple[int, str]]] = {}  # project slug -> {name: (id, title)}
    for readme in sorted(root.glob("Projects/*/README.md")):
        text = read(readme)
        front = _front(text)
        if text is None or front is None or _kind(front) != "project" or not (names := _names(front.group(2))):
            continue
        slug = readme.parent.name
        made[slug] = {}
        held = max((_handle(f) for f in (readme.parent / "stages").glob("*.md")), default=0)
        for handle, name in enumerate(names, start=held + 1):
            file = readme.parent / "stages" / f"{next_id:04d}-{word_slugify(name)}.md"
            file.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(file, f"---\ntype: stage\ntitle: {_quote(name)}\nhandle: {handle}\n---\n")
            made[slug][name] = (next_id, name)
            next_id += 1
        head = _STAGES.sub("", front.group(2), count=1).rstrip("\n")
        atomic_write_text(readme, front.group(1) + head + text[front.end(2) :])
        say(
            f"{slug}: {len(names)} stage(s) made from its stages list, in the list's order "
            "(check it: a list kept alphabetically lost its order)"
        )
    if made:
        _link_pages(root, made, say)


def _quote(name: str) -> str:
    return "'" + name.replace("'", "''") + "'" if re.search(r"[:#\[\]{}&*!|>'\"%@`,]|^[-?\s]|\s$", name) else name


def _link_pages(root: Path, made: dict[str, dict[str, tuple[int, str]]], say: Callable[[str], None]) -> None:
    unmatched: list[str] = []
    for path in notes(root):
        text = read(path)
        front = _front(text)
        if text is None or front is None or (line := _STAGE_LINE.search(front.group(2))) is None:
            continue
        value = _unquote(line.group(2))
        if value.startswith("[["):
            continue
        rel = path.relative_to(root)
        homes = [s for s in made if rel.parts[:2] == ("Projects", s) or f"project/{s}" in front.group(2)]
        hit = next((made[s][value] for s in homes if value in made[s]), None)
        if hit is None:
            unmatched.append(f"{rel}: stage {value!r} names none of its project's stages")
            continue
        link = f"'[[stage/{hit[0]}|{hit[1].replace(chr(39), chr(39) * 2)}]]'"
        head = front.group(2)[: line.start()] + line.group(1) + link + front.group(2)[line.end() :]
        atomic_write_text(path, front.group(1) + head + text[front.end(2) :])
    for note in unmatched:
        say(note)
