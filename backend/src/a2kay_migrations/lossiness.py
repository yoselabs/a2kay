"""Tell whether a migration plan destroys data (epic a2kay-0fw0, design 2).

``plan_migration`` runs every step on a copy of the vault. :func:`lossy_signals` compares the copy with the original:

- a file deleted, unless another new file carries it (a note: same body and every leaf value it held; any other file:
  the same bytes), so a move is not a deletion;
- a front-matter key removed from a note whose leaf values the new note no longer holds anywhere (a value moved to another
  key, or a key renamed, keeps them);
- a note whose body changed.

Anything else (a file or key added, a value moved or renamed, a front-matter value changed under its own key) is lossless.
A step declares its class in :data:`STEP_CLASSES`; :func:`check_declared` fails a step declared lossless that the
comparison contradicts, so the declaration is checked, not trusted.
"""

from __future__ import annotations

import hashlib
import re
from typing import TYPE_CHECKING, Literal

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

if TYPE_CHECKING:
    from collections.abc import Mapping

StepClass = Literal["lossless", "lossy"]

#: Each step ``migrate_vault`` runs, and whether it adds, moves or reshapes data (lossless) or can destroy some (lossy).
#: A step that is unsure is lossy: a lossy plan only costs the owner a supervised run.
STEP_CLASSES: dict[str, StepClass] = {
    "rename_kernel_kinds": "lossless",  # kinds renamed, files and links follow
    "migrate_conversations": "lossless",  # call -> conversation; recorded_at -> started_at
    "_migrate_ontology": "lossless",  # kind files edited as YAML, comments kept
    "_refresh_shipped_kinds": "lossless",  # replaces a copy only when it equals an older shipped one, or the owner names it
    "split_constitution": "lossy",  # removes shipped rules from constitution.md: a note body changes
    "_refresh_seed_files": "lossless",  # replaces a stub only when it still equals the stub it last equalled
    "migrate_kinds": "lossless",  # a kind declares its id; positions become handles
    "_move_register_folders": "lossless",  # register -> list: folders and types renamed
    "migrate_entities": "lossless",  # the id moves into the file name, the number into ``handle``
    "migrate_written_ids": "lossless",  # links follow the new ids
    "_link_owner_decisions": "lossless",  # decided_by becomes a link
    "migrate_records": "lossy",  # a call's body becomes its minutes, its transcript an attachment: bodies change
    "migrate_observations": "lossless",  # moved by month, nature -> method with the old word kept in extra.nature_was
    "migrate_provenance": "lossless",  # adds one line
    "migrate_action_items": "lossy",  # the Action items section is rewritten as grammar lines: bodies change
    "migrate_speakers": "lossless",  # fills an unassigned ``me``, keeps held assignments
    "migrate_excerpts": "lossy",  # no_excerpt: translated is replaced by paraphrased: the old word is gone
    "migrate_assessments": "lossy",  # drops ``confidence``
    "migrate_stages": "lossy",  # a project's stages list is dropped; its values live on in other files
    "migrate_research_projects": "lossy",  # a project's research list is dropped; its values live on in other files
    "migrate_task_sources": "lossless",  # sources join derived_from in the same file
    "migrate_retired_commitments": "lossy",  # deletes action_item notes, drops actions_reviewed
    "_job_copies": "lossy",  # removes the copy of a bundled or retired job (git keeps it)
    "_record_format": "lossless",  # stamps .a2kay/vault-format.yml
}


class ClassContradiction(AssertionError):  # noqa: N818 - a failed declaration reads as a failed assertion
    """A step declared lossless whose copy shows data destroyed."""


_FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_YAML = YAML(typ="safe")


class _Note:
    """A note split into its front matter's keys and leaf values and its body."""

    def __init__(self, data: bytes) -> None:
        text = data.decode("utf-8", "replace")
        match = _FRONT.match(text)
        self.body = text[match.end() :] if match else text
        self.front_text = match.group(1) if match else ""
        self.leaves: dict[str, set[str]] = {}
        self.readable = True
        if match:
            try:
                loaded = _YAML.load(match.group(1))
            except YAMLError:
                loaded = None
            if isinstance(loaded, dict):
                _walk(loaded, "", self.leaves)
            else:
                self.readable = False

    @property
    def values(self) -> set[str]:
        return set().union(*self.leaves.values()) if self.leaves else set()


def _walk(node: object, path: str, into: dict[str, set[str]]) -> None:
    if isinstance(node, dict):
        mapping: dict[object, object] = node
        for key, value in mapping.items():
            _walk(value, f"{path}.{key}" if path else str(key), into)
    elif isinstance(node, list):
        items: list[object] = node
        for value in items:
            _walk(value, path, into)
    elif node is not None:
        into.setdefault(path, set()).add(str(node))


def _is_note(rel: str) -> bool:
    return rel.endswith(".md")


def lossy_signals(before: Mapping[str, bytes], after: Mapping[str, bytes]) -> list[str]:
    """One sentence per way the copy destroys data, ``path: what``, sorted; empty when the plan is lossless."""
    added = {rel: data for rel, data in after.items() if rel not in before}
    added_notes = {rel: _Note(data) for rel, data in added.items() if _is_note(rel)}
    added_bytes = {hashlib.sha256(data).digest() for rel, data in added.items() if not _is_note(rel)}
    signals: list[str] = []
    for rel, data in before.items():
        if rel not in after:
            if not _carried(rel, data, added_notes, added_bytes):
                signals.append(f"{rel}: deleted")
        elif _is_note(rel) and data != after[rel]:
            signals.extend(_note_signals(rel, _Note(data), _Note(after[rel])))
    return sorted(signals)


def _carried(rel: str, data: bytes, added_notes: Mapping[str, _Note], added_bytes: set[bytes]) -> bool:
    if not _is_note(rel):
        return hashlib.sha256(data).digest() in added_bytes
    old = _Note(data)
    return any(new.body == old.body and not _dropped(old, new) for new in added_notes.values())


def _dropped(old: _Note, new: _Note) -> list[str]:
    """The key paths ``old`` held that ``new`` lacks and whose leaf values ``new`` holds under no key."""
    return sorted(path for path in old.leaves.keys() - new.leaves.keys() if not old.leaves[path] <= new.values)


def _note_signals(rel: str, old: _Note, new: _Note) -> list[str]:
    signals = [f"{rel}: dropped {path}" for path in _dropped(old, new)]
    if old.body != new.body:
        signals.append(f"{rel}: body changed")
    if not old.readable and old.front_text != new.front_text:
        signals.append(f"{rel}: front matter changed")
    return signals


def check_declared(step: str, declared: StepClass, before: Mapping[str, bytes], after: Mapping[str, bytes]) -> None:
    """Fail when ``step`` declared itself lossless and its copy shows data destroyed."""
    if declared == "lossless" and (signals := lossy_signals(before, after)):
        msg = f"{step} is declared lossless but its copy shows: {'; '.join(signals)}"
        raise ClassContradiction(msg)
