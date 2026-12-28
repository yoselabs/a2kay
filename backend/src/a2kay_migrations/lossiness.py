from __future__ import annotations

import hashlib
import re
from typing import TYPE_CHECKING, Literal

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

if TYPE_CHECKING:
    from collections.abc import Mapping

StepClass = Literal["lossless", "lossy"]

STEP_CLASSES: dict[str, StepClass] = {
    "rename_kernel_kinds": "lossless",
    "migrate_conversations": "lossless",
    "_migrate_ontology": "lossless",
    "_refresh_shipped_kinds": "lossless",
    "split_constitution": "lossy",
    "_refresh_seed_files": "lossless",
    "migrate_kinds": "lossless",
    "_move_register_folders": "lossless",
    "migrate_entities": "lossless",
    "migrate_written_ids": "lossless",
    "_link_owner_decisions": "lossless",
    "migrate_records": "lossy",
    "migrate_observations": "lossless",
    "migrate_provenance": "lossless",
    "migrate_action_items": "lossy",
    "migrate_speakers": "lossless",
    "migrate_excerpts": "lossy",
    "migrate_assessments": "lossy",
    "migrate_stages": "lossy",
    "migrate_research_projects": "lossy",
    "migrate_task_sources": "lossless",
    "migrate_retired_commitments": "lossy",
    "_job_copies": "lossy",
    "_record_format": "lossless",
}


class ClassContradiction(AssertionError):  # noqa: N818
    pass


_FRONT = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_YAML = YAML(typ="safe")


class _Note:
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
    return sorted(path for path in old.leaves.keys() - new.leaves.keys() if not old.leaves[path] <= new.values)


def _note_signals(rel: str, old: _Note, new: _Note) -> list[str]:
    signals = [f"{rel}: dropped {path}" for path in _dropped(old, new)]
    if old.body != new.body:
        signals.append(f"{rel}: body changed")
    if not old.readable and old.front_text != new.front_text:
        signals.append(f"{rel}: front matter changed")
    return signals


def check_declared(step: str, declared: StepClass, before: Mapping[str, bytes], after: Mapping[str, bytes]) -> None:
    if declared == "lossless" and (signals := lossy_signals(before, after)):
        msg = f"{step} is declared lossless but its copy shows: {'; '.join(signals)}"
        raise ClassContradiction(msg)
