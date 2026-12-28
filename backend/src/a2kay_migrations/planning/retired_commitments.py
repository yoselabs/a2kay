"""Retire ``action_item``, ``conversation.actions_reviewed`` and ``task.source_action``: a step of ``a2kay migrate``.

(ADR 0075 amendment of 2026-11-25, vault format 15.)

- A note of kind ``action_item`` is deleted, with the vault's copy of the kind file when that copy is a version a2kay
  shipped (an edited copy is kept and reported). The legacy lines are **not** converted into tasks.
- A conversation loses its ``actions_reviewed`` map.
- A task's ``source_action`` leaves the front matter; its conversation joins ``derived_from`` and its quote becomes one
  excerpt of that record, unless the task already holds either.

Nothing else in a file moves, and a second run finds nothing to do. A file whose front matter cannot be read as YAML is left as it is.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, cast

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.bootstrap.install import kind_digest
from a2kay_migrations.kind_rename import listed, notes, read
from a2kay_migrations.ontology.shipped_kinds import was_shipped
from a2kay_migrations.planning.task_sources import _target

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_BLOCK = r"[^\n]*\n?(?:(?:[ \t]+[^\n]*|-[^\n]*)\n?)*"
_REVIEWED = re.compile(r"^actions_reviewed:" + _BLOCK, re.MULTILINE)
_SOURCE = re.compile(r"^source_action:" + _BLOCK, re.MULTILINE)
_DERIVED = re.compile(r"^derived_from:" + _BLOCK, re.MULTILINE)
_EXCERPTS = re.compile(r"^excerpts:" + _BLOCK, re.MULTILINE)
_YAML = YAML(typ="safe")
_KIND = "action_item.yml"


def _kind(front: str) -> str | None:
    match = re.search(r"^type:[ \t]*['\"]?([\w-]+)['\"]?[ \t]*$", front, re.MULTILINE)
    return match.group(1) if match else None


def _load(front: str) -> dict[str, object] | None:
    try:
        loaded = _YAML.load(front)
    except YAMLError:
        return None
    return loaded if isinstance(loaded, dict) else None


def _quote(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _links(held: object) -> list[str]:
    items: list[object] = list(held) if isinstance(held, list) else ([held] if isinstance(held, str) else [])
    return [text for n in items if (text := str(n).strip())]


def _without_source(front: str, doc: dict[str, object]) -> str:
    """The front matter with ``source_action`` replaced by a ``derived_from`` link and an excerpt."""
    source = doc.get("source_action")
    held: dict[str, object] = source if isinstance(source, dict) else {}
    link = str(held.get("conversation", "")).strip()
    quote = str(held.get("quote", "")).strip()
    if not link:
        return _SOURCE.sub("", front, count=1).rstrip("\n")
    derived = _links(doc.get("derived_from"))
    if all(_target(item) != _target(link) for item in derived):
        derived.append(link)
    held_excerpts = cast("list[object]", doc.get("excerpts")) if isinstance(doc.get("excerpts"), list) else []
    excerpts = [cast("dict[str, object]", e) for e in held_excerpts if isinstance(e, dict)]
    if quote and not any(_target(str(e.get("record", ""))) == _target(link) and str(e.get("quote", "")) == quote for e in excerpts):
        excerpts.append({"record": link, "quote": quote})
    derived_block = "derived_from:\n" + "".join(f"  - {_quote(item)}\n" for item in derived)
    excerpts_block = (
        "excerpts:\n"
        + "".join(
            "".join(f"  {'-' if i == 0 else ' '} {key}: {_quote(value)}\n" for i, (key, value) in enumerate(e.items())) for e in excerpts
        )
        if excerpts
        else ""
    )
    # A block the task already has is rewritten where it stands; a missing one takes the place of ``source_action``.
    fresh = ("" if _DERIVED.search(front) else derived_block) + ("" if _EXCERPTS.search(front) or not excerpts else excerpts_block)
    out = _SOURCE.sub(lambda _m: fresh, front, count=1)
    out = _DERIVED.sub(lambda _m: derived_block, out, count=1) if _DERIVED.search(out) and fresh.find(derived_block) < 0 else out
    if excerpts and _EXCERPTS.search(out) and fresh.find(excerpts_block) < 0:
        out = _EXCERPTS.sub(lambda _m: excerpts_block, out, count=1)
    return out.rstrip("\n")


def _retire_kind_file(layout: VaultLayout, say: Callable[[str], None]) -> None:
    copy = layout.ontology_dir / _KIND
    if not copy.is_file():
        return
    if was_shipped(_KIND, kind_digest(copy)):
        copy.unlink()
        say("ontology/action_item.yml deleted: the kind is retired")
    else:
        say(
            "kept ontology/action_item.yml (you edited it): the kind is retired, so it only keeps a dead kind registered; "
            "delete it by hand when you no longer need it (git keeps it)"
        )


def migrate_retired_commitments(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Delete the ``action_item`` notes, drop ``actions_reviewed`` and move ``source_action``; say what changed."""
    deleted: list[Path] = []
    dropped: list[Path] = []
    moved: list[Path] = []
    for path in notes(layout.vault_root):
        text = read(path)
        if text is None or (front := _FRONT.match(text)) is None:
            continue
        kind, head = _kind(front.group(2)), front.group(2)
        if kind == "action_item":
            path.unlink()
            deleted.append(path)
        elif kind == "conversation" and _REVIEWED.search(head):
            atomic_write_text(path, front.group(1) + _REVIEWED.sub("", head, count=1).rstrip("\n") + text[front.end(2) :])
            dropped.append(path)
        elif kind == "task" and _SOURCE.search(head) and (doc := _load(head)) is not None:
            atomic_write_text(path, front.group(1) + _without_source(head, doc) + text[front.end(2) :])
            moved.append(path)
    root = layout.vault_root
    if deleted:
        say(f"{len(deleted)} action_item file(s) deleted, the legacy lines are not converted into tasks: {listed(root, deleted)}")
    if dropped:
        say(f"conversation.actions_reviewed dropped on {len(dropped)} conversation(s): {listed(root, dropped)}")
    if moved:
        say(f"task.source_action moved into derived_from and an excerpt on {len(moved)} task(s): {listed(root, moved)}")
    _retire_kind_file(layout, say)
