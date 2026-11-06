"""Who the vault's owner is, by name, for the Action items step (ADR 0075).

The names come from the vault's profile (``Profile/me.md``: ``title``, ``legal_name`` and ``aliases``), so the
migration never carries a name of its own; ``A2KAY_MIGRATE_OWNER_NAMES`` (comma-separated) replaces them when set.
A label matches by whole name or by initials (``Denis T.`` for ``Denis Tomilin``). A first name alone matches only
when no other person in the vault shares it: otherwise it is **unsure**, and the step reports it instead of
guessing. Another person's name is never ``me``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---", re.DOTALL)
_PERSON = re.compile(r"^type:[ \t]*['\"]?person['\"]?[ \t]*$", re.MULTILINE)
_TITLE = re.compile(r"^title:[ \t]*['\"]?(?P<value>.*?)['\"]?[ \t]*$", re.MULTILINE)
_YAML = YAML(typ="safe")

Verdict = Literal["me", "other", "unsure"]


def tokens(name: str) -> tuple[str, ...]:
    """A name as case-folded words with the dots of initials removed: ``Denis T.`` is ``("denis", "t")``."""
    return tuple(name.replace(".", " ").casefold().split())


@dataclass(frozen=True)
class Owner:
    """The owner's full names (as tokens) and the first names other people in the vault carry."""

    names: tuple[tuple[str, ...], ...] = ()
    rivals: frozenset[str] = frozenset()

    def judge(self, label: str) -> Verdict:
        """Is ``label`` the owner (``me``), someone else, or too ambiguous to say (``unsure``)?"""
        said = tokens(label)
        for full in self.names:
            if not said or len(said) > len(full):
                continue
            if not all(a == b or (len(a) == 1 and b.startswith(a)) for a, b in zip(said, full, strict=False)):
                continue
            if len(said) == 1 and len(full) > 1 and said[0] in self.rivals:
                return "unsure"
            return "me"
        return "other"


def load_owner(layout: VaultLayout) -> Owner:
    """The owner from ``A2KAY_MIGRATE_OWNER_NAMES`` if set, else from the vault's profile; empty when neither says."""
    forced = [n for n in (p.strip() for p in os.environ.get("A2KAY_MIGRATE_OWNER_NAMES", "").split(",")) if n]
    names = forced or _profile_names(layout.vault_root / "Profile" / "me.md")
    full = tuple(sorted({t for t in map(tokens, names) if t}))
    own_titles = set(full)
    rivals = {t[0] for t in _person_titles(layout.vault_root) if t and t not in own_titles}
    return Owner(full, frozenset(rivals))


def _profile_names(profile: Path) -> list[str]:
    if not profile.is_file():
        return []
    card = _FRONT.match(profile.read_text(encoding="utf-8"))
    if card is None:
        return []
    try:
        raw: object = _YAML.load(card["front"])
    except YAMLError:
        return []
    if not isinstance(raw, dict):
        return []
    found: list[str] = []
    for key in ("title", "legal_name"):
        value = raw.get(key)
        if isinstance(value, str):
            found.append(value)
    aliases = raw.get("aliases")
    if isinstance(aliases, list):
        found.extend(a for a in aliases if isinstance(a, str))
    elif isinstance(aliases, str):
        found.append(aliases)
    return found


def _person_titles(vault_root: Path) -> list[tuple[str, ...]]:
    out: list[tuple[str, ...]] = []
    for path in sorted(vault_root.rglob("README.md")):
        if any(part.startswith(".") for part in path.relative_to(vault_root).parts):
            continue
        try:
            card = _FRONT.match(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if card is None or not _PERSON.search(card["front"]):
            continue
        title = _TITLE.search(card["front"])
        if title is not None:
            out.append(tokens(title["value"]))
    return out
