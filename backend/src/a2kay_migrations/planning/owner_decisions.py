"""Decisions name a person: ``decided_by: owner`` linked to the owner's person."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, cast

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.vault.vault_config import config_path

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.vault.layout import VaultLayout
    from a2kay_migrations.tally import Tally

from a2kay_migrations.ontology.entity_files import FRONT, entity_files

_YAML_SAFE = YAML(typ="safe")


_OWNER_LINE = re.compile(r"^decided_by:[ \t]*['\"]?owner['\"]?[ \t]*$", re.MULTILINE)
_TITLE_LINE = re.compile(r"^(?:title|legal_name):[ \t]*['\"]?(?P<value>.*?)['\"]?[ \t]*$", re.MULTILINE)
_ID_LINE = re.compile(r"^id:[ \t]*['\"]?(?P<value>[^'\"\n]+?)['\"]?[ \t]*$", re.MULTILINE)
_PERSON_TYPE = re.compile(r"^type:[ \t]*['\"]?person['\"]?[ \t]*$", re.MULTILINE)


def link_owner_decisions(layout: VaultLayout, tally: Tally, say: Callable[[str], None]) -> None:
    """Point ``decided_by: owner`` at the owner's person, and report the decisions that still name no one.

    The owner is the person ``owner:`` names in ``.a2kay/config.yml``; failing that, the one person
    whose title is the profile's title or legal name. A session's decision, and one that names no
    one, stay as they are: they need a person, or to become an option, and only the owner can say which.
    """
    if tally.owner_decisions:
        found = _owner_of(layout)
        if found is None:
            say(
                f"{len(tally.owner_decisions)} decision(s) say decided_by: owner, and the owner's person is not known: "
                "set `owner: person/<slug>` in .a2kay/config.yml and run `a2kay migrate` again"
            )
        else:
            link, label = found
            for path in tally.owner_decisions:
                text = path.read_text(encoding="utf-8")
                atomic_write_text(path, _OWNER_LINE.sub(f"decided_by: '{link}'", text, count=1))
            say(f"linked {len(tally.owner_decisions)} decision(s) decided by the owner to {label}")
    if tally.to_review:
        shown = ", ".join(sorted(Path(p).relative_to(layout.vault_root).as_posix() for p in tally.to_review)[:10])
        more = f" and {len(tally.to_review) - 10} more" if len(tally.to_review) > 10 else ""
        say(
            f"{len(tally.to_review)} decision(s) to review: decided_by is session or missing, and a decision names a person. "
            f"Link one, or file the choice as an option or a question: {shown}{more}"
        )


def _configured_owner(layout: VaultLayout) -> str | None:
    """The ``owner:`` setting of ``.a2kay/config.yml`` (``person/<slug>``), if it holds a usable one."""
    path = config_path(layout.vault_root)
    if not path.is_file():
        return None
    try:
        raw: object = _YAML_SAFE.load(path.read_text(encoding="utf-8"))
    except YAMLError:
        return None
    named = cast("dict[str, object]", raw).get("owner") if isinstance(raw, dict) else None
    return named if isinstance(named, str) and re.fullmatch(r"person/[a-z0-9]+(?:-[a-z0-9]+)*", named) else None


def _owner_of(layout: VaultLayout) -> tuple[str, str] | None:
    """The owner's person as a link and as a label for the report, or ``None`` when it cannot be told."""
    named = _configured_owner(layout)
    if named is not None:
        return f"[[{named}]]", named
    profile = layout.vault_root / "Profile" / "me.md"
    if not profile.is_file():
        return None
    card = FRONT.match(profile.read_text(encoding="utf-8"))
    titles = {str(m.group("value")).lower() for m in _TITLE_LINE.finditer(card.group(2))} - {""} if card else set()
    people: list[tuple[str, str | None]] = []
    for path in entity_files(layout.vault_root):
        person = FRONT.match(path.read_text(encoding="utf-8"))
        if person is None or not _PERSON_TYPE.search(person.group(2)):
            continue
        title = _TITLE_LINE.search(person.group(2))
        if title is not None and str(title.group("value")).lower() in titles:
            ident = _ID_LINE.search(person.group(2))
            people.append((str(title.group("value")), str(ident.group("value")) if ident else None))
    if len(people) != 1:
        return None
    title, ident = people[0]
    return (f"[[person/{ident}]]", f"person/{ident}") if ident else (f"[[{title}]]", f"the person {title}")
