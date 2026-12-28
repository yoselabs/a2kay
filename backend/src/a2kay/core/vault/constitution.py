from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING

from any_markdown import Markdown

if TYPE_CHECKING:
    from collections.abc import Collection

GLOBAL_SCOPE = "global"
KERNEL_PLUGIN = "kernel"

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def without_comments(text: str) -> str:
    return _HTML_COMMENT.sub("", text)


def _is_placeholder(body: str) -> bool:
    return not _HTML_COMMENT.sub("", body).strip()


@dataclass
class Constitution:
    """Parsed constitution: the ``global`` body and a map of scope → section body."""

    global_body: str | None = None
    sections: dict[str, str] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return self.global_body is None and not self.sections

    def scoped_to(self, field_names: Collection[str]) -> list[str]:
        return list(dict.fromkeys(self.sections[scope] for scope in sorted(self.sections) if scope in field_names))

    def then(self, other: Constitution) -> Constitution:
        global_body = _join(self.global_body, other.global_body)
        sections = dict(self.sections)
        for scope, body in other.sections.items():
            sections[scope] = _join(sections.get(scope), body) or ""
        return Constitution(global_body=global_body, sections={s: b for s, b in sections.items() if b})


_UNIT_BREAK = re.compile(r"\n\s*\n|\n(?=- )")


def _units(body: str) -> list[str]:
    return [u for u in _UNIT_BREAK.split(body) if u.strip()]


def _join(first: str | None, second: str | None) -> str | None:
    if not second:
        return first or None
    if not first:
        return second
    seen = {" ".join(u.split()) for u in _units(first)}
    fresh = [u for u in _units(second) if " ".join(u.split()) not in seen]
    return "\n\n".join([first, *fresh]) if fresh else first


def parse(text: str) -> Constitution:
    scopes: dict[str, list[str]] = {}
    for s in Markdown(text).sections:
        if s.level == 2:
            for scope in (name.strip() for name in s.heading.split(",")):
                if scope:
                    scopes.setdefault(scope, []).extend(text[s.start : s.end].splitlines()[1:])

    global_body: str | None = None
    sections: dict[str, str] = {}
    for scope, body_lines in scopes.items():
        body = without_comments("\n".join(body_lines)).strip()
        if _is_placeholder(body):
            continue
        if scope == GLOBAL_SCOPE:
            global_body = body
        else:
            sections[scope] = body
    return Constitution(global_body=global_body, sections=sections)


def _plugin_constitution(plugin: str) -> Path:
    return Path(str(files("a2kay.bootstrap"))) / "plugins" / plugin / "constitution.md"


def plugin_rules(plugins: Collection[str]) -> Constitution:
    texts = [
        p.read_text(encoding="utf-8")
        for name in sorted(plugins, key=lambda n: (n != KERNEL_PLUGIN, n))
        if (p := _plugin_constitution(name)).is_file()
    ]
    return parse("\n\n".join(texts))


def read(path: Path) -> Constitution:
    if not path.exists():
        return Constitution()
    return parse(path.read_text(encoding="utf-8"))


__all__ = ["GLOBAL_SCOPE", "KERNEL_PLUGIN", "Constitution", "parse", "plugin_rules", "read", "without_comments"]
