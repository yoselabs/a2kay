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
copied into a vault), then the vault's own file, which holds only its owner's rules.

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

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.vault_config import read_vault_config

if TYPE_CHECKING:
    from collections.abc import Collection

GLOBAL_SCOPE = "global"
#: The plugin every other builds on: its rules come first.
KERNEL_PLUGIN = "kernel"

#: a2kay's own constitution (ADR 0042 item 12): what the engine tells every agent before the
#: plugins' and the vault's rules. A vault switches it off with ``engine_constitution: false`` in its config.
ENGINE_RULES = """\
## The admission ladder

A new idea lands on the lowest rung that holds it:

1. A field value or tag: a state, a role, a purpose (shared, paid, for-the-renovation).
2. A list that declares its item fields: groceries, bicycles, a toy collection.
3. An aspect of an existing kind: the plugin's own prefixed fields on that kind's entity (crm.stage on a person).
4. A kind.

A kind must pass three gates:

- It stays for the instance's whole life (permanent).
- A question an agent must answer needs it.
- It differs from its nearest kind by what it is, not by purpose or owner.

And it needs one reason: another kind links to it as itself; the engine enforces something only it has; agents would misfile it otherwise.

## Writing entities

Each rule is checked before a write lands; `intro(kind=…)` has a kind's own.

- Title: plain text, no link markup.
- Links store `[[type/id|label]]`, never a path; write `type/id`, a name or handle (`[[ADR 0007]]`).
- A label is the target's title, alias or handle, not its kind (`|observation`), status (`|refused`)
  or evidence (`|WBS`); to cite briefly, alias the target.
- A link field may name what is not created yet: it binds when it appears. A body `[[link]]` must bind now.
- A kind that expects a body is refused without one.
- One title per kind, one alias or handle, under a parent: `find` before creating.
- A field's value goes in that field, not `extra`.
"""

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
        kind declaring those fields is written by (``intro(kind=…)`` and ``ontology.describe``). A body
        a heading names under several fields is delivered once."""
        return list(dict.fromkeys(self.sections[scope] for scope in sorted(self.sections) if scope in field_names))

    def then(self, other: Constitution) -> Constitution:
        """This constitution followed by ``other``: each scope's bodies joined, this one's first.

        The plugins' rules ``then`` the vault's own: a kind's write-time slice carries both, in that order."""
        bodies = [b for b in (self.global_body, other.global_body) if b]
        sections = dict(self.sections)
        for scope, body in other.sections.items():
            sections[scope] = f"{sections[scope]}\n\n{body}" if scope in sections else body
        return Constitution(global_body="\n\n".join(bodies) or None, sections=sections)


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


def engine_enabled(vault_root: Path) -> bool:
    """Whether the vault leaves a2kay's own constitution in (``engine_constitution`` in its config).
    A malformed config leaves it on: intro must still orient an agent in a vault with a broken file."""
    try:
        return read_vault_config(vault_root).engine_constitution
    except InvalidArgumentError:
        return True


def read(path: Path) -> Constitution:
    """Read + parse the constitution at ``path``; an absent file parses to empty."""
    if not path.exists():
        return Constitution()
    return parse(path.read_text(encoding="utf-8"))


__all__ = ["GLOBAL_SCOPE", "KERNEL_PLUGIN", "Constitution", "parse", "plugin_rules", "read", "without_comments"]
