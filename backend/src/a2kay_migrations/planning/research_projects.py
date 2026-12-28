"""The research step of ``a2kay migrate`` (ADR 0085, vault format 12).

``research.projects`` links the projects a research serves and ``project.research`` (the parent-side list) is gone. For each
project holding the list, each entry is copied onto its research's ``projects`` (once; a research already naming the project is
left as it is) and the list is dropped from the project. An entry whose research does not exist is asked (ADR 0084,
``research-missing``: ``drop`` it or ``create`` the research), never skipped; the project keeps its list until every entry is
resolved. The step reads the files on disk, so a rerun finishes what the first left. Only the lines a step names are edited.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay_migrations.kind_rename import read
from a2kay_migrations.questions import Question

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay_migrations.questions import Inquiry

_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_TYPE = re.compile(r"^type:[ \t]*['\"]?(\w+)['\"]?[ \t]*$", re.MULTILINE)
_BLOCK = r"[^\n]*\n?(?:(?:[ \t]+[^\n]*|-[^\n]*)\n?)*"
_RESEARCH = re.compile(r"^research:" + _BLOCK, re.MULTILINE)
_PROJECTS = re.compile(r"^projects:" + _BLOCK, re.MULTILINE)
_SLUG = re.compile(r"research/([^|\]\s]+)(?:\|([^\]]*))?")
_TITLE = re.compile(r"^title:[ \t]*(.*?)[ \t]*$", re.MULTILINE)
_YAML = YAML(typ="safe")


def _front(text: str | None) -> re.Match[str] | None:
    return _FRONT.match(text) if text is not None else None


def _list(front: str, key: str) -> list[str]:
    try:
        loaded = _YAML.load(front)
    except YAMLError:
        return []
    held = loaded.get(key) if isinstance(loaded, dict) else None
    items: list[object] = list(held) if isinstance(held, list) else ([held] if isinstance(held, str) else [])
    return [text for n in items if (text := str(n).strip())]


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _entries(front: str) -> list[tuple[str, str | None]]:
    """``(research id, label)`` of each entry the project's ``research`` list names, once, in order."""
    found: dict[str, str | None] = {}
    for item in _list(front, "research"):
        if hit := _SLUG.search(item):
            found.setdefault(hit.group(1), hit.group(2) or None)
    return list(found.items())


def migrate_research_projects(layout: VaultLayout, say: Callable[[str], None], inquiry: Inquiry) -> None:
    """Copy each project's ``research`` entries onto the researches, drop the list, and ask about an entry with no research."""
    if not inquiry.active:
        return
    root = layout.vault_root
    links, projects = 0, 0
    for readme in sorted(root.glob("Projects/*/README.md")):
        text = read(readme)
        front = _front(text)
        if text is None or front is None or (m := _TYPE.search(front.group(2))) is None or m.group(1) != "project":
            continue
        entries = _entries(front.group(2))
        if not entries:
            continue
        slug = readme.parent.name
        named = _TITLE.search(front.group(2))
        title = (named.group(1).strip("'\" ") if named else "") or slug
        link = f"[[project/{slug}|{title}]]"
        moved, settled = 0, True
        for research, label in entries:
            target = root / "Researches" / research / "README.md"
            if not target.is_file():
                answer = inquiry.ask(
                    Question(
                        f"research-missing:{slug}:{research}",
                        f"project/{slug}",
                        f"project {slug} lists research/{research}, which does not exist. `create` it (a research serving {slug}) "
                        "or `drop` the entry",
                        ("drop", "create"),
                    )
                )
                if answer is None:
                    settled = False
                    continue
                if answer == "create":
                    _make_research(target, research, label, link)
                    moved += 1
                continue
            moved += _add_project(target, slug, link)
        links += moved
        projects += bool(moved)
        if settled:
            head = _RESEARCH.sub("", front.group(2), count=1).rstrip("\n")
            atomic_write_text(readme, front.group(1) + head + text[front.end(2) :])
        _report(say, slug, moved, settled=settled)
    if links:
        say(f"research: {links} link(s) across {projects} project(s) written onto the researches")


def _report(say: Callable[[str], None], slug: str, moved: int, *, settled: bool) -> None:
    """One sentence for a project: the links written onto its researches, and whether its list is dropped or waits for an answer."""
    if settled and moved:
        say(f"{slug}: {moved} research(es) now name it in `projects`; the project's research list is dropped")
    elif settled:
        say(f"{slug}: the research list is dropped (its researches already named it, or the entries were dropped)")
    elif moved:
        say(f"{slug}: {moved} research(es) now name it in `projects`; an entry waits for an answer, so the project's list stays")
    else:
        say(f"{slug}: an entry waits for an answer, so the project's research list stays")


def _make_research(target: Path, research: str, label: str | None, link: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    title = label or research.replace("-", " ").capitalize()
    atomic_write_text(target, f"---\ntype: research\ntitle: {_quote(title)}\nprojects:\n  - {_quote(link)}\n---\n")


def _add_project(target: Path, slug: str, link: str) -> int:
    """Add ``link`` to the research file's ``projects`` unless it names the project already; ``1`` when it wrote."""
    text = read(target)
    front = _front(text)
    if text is None or front is None:
        return 0
    held = _list(front.group(2), "projects")
    if any(f"project/{slug}" in item and re.search(rf"project/{re.escape(slug)}(?![\w-])", item) for item in held):
        return 0
    head = _PROJECTS.sub("", front.group(2), count=1).rstrip("\n")
    block = "projects:\n" + "".join(f"  - {_quote(item)}\n" for item in [*held, link])
    atomic_write_text(target, front.group(1) + head + "\n" + block.rstrip("\n") + text[front.end(2) :])
    return 1
