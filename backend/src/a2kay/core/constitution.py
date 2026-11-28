"""Parse the ingestion constitution (`.a2kay/constitution.md`).

The constitution is cross-cutting ingestion *judgment* rules — the advisory layer
above validation (which is mechanical/blocking) and per-type ``when_to_use`` guidance.
It is prose with just-enough structure: each top-level ``##`` heading names a **scope**
— the literal ``global`` (rules that bind every entity) or a field name (e.g.
``statements``, ``strength``), or several separated by commas (``doc_type, source_type``: one rule for
two kinds that share no field). Heading-matching lets a rule be delivered to exactly the
ingest it governs (``ontology.describe`` returns ``global`` + the sections whose heading
matches a field the type declares), while the file stays plain markdown a human authors
and git versions.

Two sources, sent in this order (ADR 0056): the rules the installed plugins ship
(``plugin_rules``: the kernel's brief and scoped rules, read from the installed a2kay, never
copied into a vault), then the vault's own file, which holds only its owner's rules. a2kay sends no rules of its
own (ADR 0068): the admission ladder is in the ontology-editing verbs' help, and a refused write names its fix.

Stateless: re-read per call (the files are small, edits rare); nothing is persisted or
derived. Headings other than ``global`` are matched verbatim by consumers — the parser
does NOT validate that a heading corresponds to a real field.
"""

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
#: The plugin every other builds on: its rules come first.
KERNEL_PLUGIN = "kernel"

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def without_comments(text: str) -> str:
    """``text`` without its HTML comments: an owner-authored seed's notes to its human author are never sent to an agent."""
    return _HTML_COMMENT.sub("", text)


def _is_placeholder(body: str) -> bool:
    """True if ``body`` carries no real rule — only HTML comments and whitespace.

    A seeded section (``<!-- add rules here -->``) is not yet a rule; treat it as
    empty so surfaces show nothing until real content accrues."""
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
        """The bodies of the sections whose heading is one of ``field_names``, by heading: the rules a
        kind declaring those fields is written by (``intro(kinds=[…])`` and ``ontology.describe``). A body
        a heading names under several fields is delivered once."""
        return list(dict.fromkeys(self.sections[scope] for scope in sorted(self.sections) if scope in field_names))

    def then(self, other: Constitution) -> Constitution:
        """This constitution followed by ``other``: each scope's bodies joined, this one's first.

        The plugins' rules ``then`` the vault's own: a kind's write-time slice carries both, in that order.
        A rule (a paragraph or a ``- `` item) ``other`` repeats word for word from this one is sent once."""
        global_body = _join(self.global_body, other.global_body)
        sections = dict(self.sections)
        for scope, body in other.sections.items():
            sections[scope] = _join(sections.get(scope), body) or ""
        return Constitution(global_body=global_body, sections={s: b for s, b in sections.items() if b})


_UNIT_BREAK = re.compile(r"\n\s*\n|\n(?=- )")


def _units(body: str) -> list[str]:
    return [u for u in _UNIT_BREAK.split(body) if u.strip()]


def _join(first: str | None, second: str | None) -> str | None:
    """``first`` then the rules of ``second`` it does not already say."""
    if not second:
        return first or None
    if not first:
        return second
    seen = {" ".join(u.split()) for u in _units(first)}
    fresh = [u for u in _units(second) if " ".join(u.split()) not in seen]
    return "\n\n".join([first, *fresh]) if fresh else first


def parse(text: str) -> Constitution:
    """Split ``text`` by its ``##`` sections, isolating the ``global`` scope.

    A repeated heading is one scope, its sections' bodies joined in order."""
    scopes: dict[str, list[str]] = {}
    for s in Markdown(text).sections:
        if s.level == 2:  # a scope is a ``##`` heading; ``## doc_type, source_type`` names two
            for scope in (name.strip() for name in s.heading.split(",")):
                if scope:
                    scopes.setdefault(scope, []).extend(text[s.start : s.end].splitlines()[1:])

    global_body: str | None = None
    sections: dict[str, str] = {}
    for scope, body_lines in scopes.items():
        body = without_comments("\n".join(body_lines)).strip()
        if _is_placeholder(body):
            # A comment-only / empty section is not yet a rule — omit it so surfaces
            # advertise a scope (or global rules) only once real content lands.
            continue
        if scope == GLOBAL_SCOPE:
            global_body = body
        else:
            sections[scope] = body
    return Constitution(global_body=global_body, sections=sections)


def _plugin_constitution(plugin: str) -> Path:
    return Path(str(files("a2kay.bootstrap"))) / "plugins" / plugin / "constitution.md"


def plugin_rules(plugins: Collection[str]) -> Constitution:
    """The rules the installed plugins ship (the kernel's brief and scoped rules), read from the installed a2kay (ADR 0056).

    Never from the vault: a vault's ``constitution.md`` holds only its owner's rules, so a rule a2kay adds or
    changes reaches every vault on the next release. The kernel comes first (every plugin builds on it), then
    the others by name; a plugin with no ``constitution.md``, or one a2kay does not bundle, adds nothing.
    """
    texts = [
        p.read_text(encoding="utf-8")
        for name in sorted(plugins, key=lambda n: (n != KERNEL_PLUGIN, n))
        if (p := _plugin_constitution(name)).is_file()
    ]
    return parse("\n\n".join(texts))


def read(path: Path) -> Constitution:
    """Read + parse the constitution at ``path``; an absent file parses to empty."""
    if not path.exists():
        return Constitution()
    return parse(path.read_text(encoding="utf-8"))


__all__ = ["GLOBAL_SCOPE", "KERNEL_PLUGIN", "Constitution", "parse", "plugin_rules", "read", "without_comments"]
