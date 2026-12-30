from __future__ import annotations

import json
import logging
import os
import re
from typing import TYPE_CHECKING

import git_porcelain as git
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

if TYPE_CHECKING:
    from collections.abc import MutableMapping, Sequence
    from pathlib import Path

_log = logging.getLogger(__name__)

_OWN = ".a2kay/"
_TEXT = (".md", ".json", ".yml", ".yaml", ".txt")
_MARKER = re.compile(rb"^(?:<{7}|>{7})(?: |\r?$)", re.MULTILINE)
_OURS = re.compile(rb"^<{7} HEAD\r?$", re.MULTILINE)
_THEIRS = re.compile(rb"^>{7} origin/", re.MULTILINE)


def fault(vault: Path, rel: str) -> str | None:
    path = vault / rel
    if not rel.lower().endswith(_TEXT) or path.is_symlink() or not path.is_file():
        return None
    data = path.read_bytes()
    if not rel.startswith(_OWN):
        return "it still holds an unfinished merge" if _OURS.search(data) and _THEIRS.search(data) else None
    if _MARKER.search(data):
        return "it still holds merge conflict markers"
    try:
        if rel.endswith(".json"):
            json.loads(data)
        elif rel.endswith((".yml", ".yaml")):
            YAML(typ="safe").load(data)
    except (ValueError, YAMLError):
        return "it cannot be read"
    return None


def sound(vault: Path, paths: Sequence[str], refused: MutableMapping[str, None]) -> list[str]:
    keep: list[str] = []
    newly_refused = 0
    for rel in paths:
        found = fault(vault, rel)
        if found is None:
            keep.append(rel)
            continue
        if rel not in refused:
            newly_refused += 1
        refused[rel] = None
    if newly_refused:
        _log.error("history: refused to commit %d file(s); the owner should inspect local history status", newly_refused)
    return keep


def unfinished_merge(vault: Path) -> git.MergeResult | None:
    bad = tuple(entry.path for entry in git.status(vault, ambient=os.environ) if fault(vault, entry.path) is not None)
    if not bad:
        return None
    return git.MergeResult("conflict", conflicted=bad, error=f"fix these files before the merge can be committed: {', '.join(bad)}")
