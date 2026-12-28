"""Who the vault's owner is, by name, for Action items and speaker attribution (ADRs 0075, 0076).

The names come from the vault's profile (``Profile/me.md``: ``title``, ``legal_name`` and ``aliases``), so the
migration never carries a name of its own; ``A2KAY_MIGRATE_OWNER_NAMES`` (comma-separated) replaces them when set.
A label matches by whole name or by initials (``Quinn H.`` for ``Quinn Harlow``). A first name alone matches only
when no other person in the vault shares it: otherwise it is **unsure**, and the step reports it instead of
guessing. Another person's name is never ``me``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, NamedTuple, cast

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---", re.DOTALL)
_YAML = YAML(typ="safe")

Verdict = Literal["me", "other", "unsure"]


def tokens(name: str) -> tuple[str, ...]:
    """A name as case-folded words with the dots of initials removed: ``Quinn H.`` is ``("quinn", "h")``."""
    return tuple(name.replace(".", " ").casefold().split())


@dataclass(frozen=True)
class Person:
    """A person of the vault (or, with no ``id``, a participant name no person entity answers to)."""

    id: str
    title: str
    aliases: tuple[str, ...] = ()

    def answers_to(self, name: str) -> bool:
        """Does a bare ``name`` (one word) mean this person: their first name, or one of their aliases?"""
        said = tokens(name)
        own = tokens(self.title)
        return bool(said) and (said == own[:1] or any(said == tokens(a) for a in self.aliases))


class Resolution(NamedTuple):
    """Who a bare name means in one conversation, and how sure that is.

    ``tier``: ``high`` (the only participant it fits is the owner's person), ``medium`` (the only one is someone else),
    ``low`` (nobody present fits; the name is an alias of the owner, so ``me`` is assumed), ``unresolved`` (more than one
    participant fits), ``none`` (not decided here: the caller falls back on the name alone).
    """

    tier: Literal["high", "medium", "low", "unresolved", "none"]
    who: str = ""
    candidates: tuple[Person, ...] = ()


@dataclass(frozen=True)
class Owner:
    """The owner's full names (as tokens), the first names other people in the vault carry, and every person."""

    names: tuple[tuple[str, ...], ...] = ()
    rivals: frozenset[str] = frozenset()
    people: tuple[Person, ...] = field(default=(), compare=False)

    def is_self(self, person: Person) -> bool:
        """Is ``person`` the owner's own person entity?"""
        return bool(person.id) and tokens(person.title) in self.names

    def resolve(self, name: str, members: tuple[Person, ...]) -> Resolution:
        """Who a bare ``name`` means among a conversation's participants (deterministic; nothing is guessed)."""
        if len(tokens(name)) != 1:
            return Resolution("none")
        fits = tuple(p for p in members if p.answers_to(name))
        mine = [p for p in fits if self.is_self(p)]
        if len(fits) == 1:
            return Resolution("high", "me") if mine else Resolution("medium", fits[0].title, fits)
        if fits:
            return Resolution("unresolved", name, fits)
        return Resolution("low", "me") if self.judge(name) == "me" else Resolution("none")

    def roster(self, front: str) -> tuple[Person, ...]:
        """The participants a conversation's front matter names: its ``people`` links and its ``participants`` names."""
        try:
            raw: object = _YAML.load(front)
        except YAMLError:
            return ()
        if not isinstance(raw, dict):
            return ()
        by_id = {p.id: p for p in self.people if p.id}
        members: dict[str, Person] = {}
        for link in _strings(raw.get("people")):
            found = re.search(r"person/([^|\]]+)", link)
            if found is not None and found[1] in by_id:
                members[found[1]] = by_id[found[1]]
        for name in _strings(raw.get("participants")):
            said = tokens(name)
            match = next((p for p in self.people if tokens(p.title) == said or any(tokens(a) == said for a in p.aliases)), None)
            person = match or Person("", name)
            members.setdefault(person.id or person.title, person)
        return tuple(members.values())

    def judge(self, label: str) -> Verdict:
        """Is ``label`` the owner (``me``), someone else, or too ambiguous to say (``unsure``)?"""
        said = tokens(label)
        verdicts = {self._match(said, full) for full in self.names} if said else set()
        return "me" if "me" in verdicts else "unsure" if "unsure" in verdicts else "other"

    def _match(self, said: tuple[str, ...], full: tuple[str, ...]) -> Verdict:
        if len(said) > len(full) or not all(a == b or (len(a) == 1 and b.startswith(a)) for a, b in zip(said, full, strict=False)):
            return "other"
        return "unsure" if len(said) == 1 and len(full) > 1 and said[0] in self.rivals else "me"


def _strings(value: object) -> list[str]:
    return [str(v) for v in cast("list[object]", value)] if isinstance(value, list) else []


def owner_person(layout: VaultLayout) -> str | None:
    """The unique person whose title is a profile title, legal name or alias; never an inferred first name."""
    names = {n.strip().casefold() for n in _profile_names(layout.vault_root / "Profile" / "me.md") if n.strip()}
    found = [p for p in _people(layout.vault_root) if p.title.strip().casefold() in names]
    return f"person/{found[0].id}" if len(found) == 1 else None


def load_owner(layout: VaultLayout) -> Owner:
    """The owner from ``A2KAY_MIGRATE_OWNER_NAMES`` if set, else from the vault's profile and the person it names.

    The person is the one whose title is the profile's title: its aliases (``Quinn``, ``QH``) are the owner's too.
    """
    forced = [n for n in (p.strip() for p in os.environ.get("A2KAY_MIGRATE_OWNER_NAMES", "").split(",")) if n]
    names = forced or _profile_names(layout.vault_root / "Profile" / "me.md")
    people = _people(layout.vault_root)
    if not forced:
        mine = {tokens(n) for n in names}
        for person in people:
            if tokens(person.title) in mine:
                names = [*names, *person.aliases]
    full = tuple(sorted({t for t in map(tokens, names) if t}))
    own = set(full)
    rivals = {tokens(p.title)[0] for p in people if tokens(p.title) and tokens(p.title) not in own}
    return Owner(full, frozenset(rivals), tuple(people))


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
        found.extend(a for a in cast("list[object]", aliases) if isinstance(a, str))
    elif isinstance(aliases, str):
        found.append(aliases)
    return found


def _people(vault_root: Path) -> list[Person]:
    """Every person's title and aliases."""
    out: list[Person] = []
    for path in sorted(vault_root.rglob("README.md")):
        if any(part.startswith(".") for part in path.relative_to(vault_root).parts):
            continue
        try:
            card = _FRONT.match(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if card is None:
            continue
        try:
            raw: object = _YAML.load(card["front"])
        except YAMLError:
            continue
        if isinstance(raw, dict) and raw.get("type") == "person" and isinstance(raw.get("title"), str):
            aliases = raw.get("aliases")
            kept = tuple(a for a in cast("list[object]", aliases) if isinstance(a, str)) if isinstance(aliases, list) else ()
            out.append(Person(path.parent.name, raw["title"], kept))
    return out
