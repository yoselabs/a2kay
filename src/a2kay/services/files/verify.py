"""Every attachment manifest in the vault against the bytes on disk (attachments-behind-a-blob-store D8).

Reads only. The manifest is the record, and git keeps it; the bytes are what an unfetched
LFS object, a lost file or a hand edit can make wrong. ``missing`` and ``mismatch`` are the
two a restore or a clone must clear, and an LFS pointer standing in for the bytes is a
``mismatch`` because its hash is not theirs.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from a2kay.core import attachments as att
from a2kay.services.files.walk import iter_entities
from a2kay.wire.models import AttachmentProblem

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType

_CHUNK = 1024 * 1024


@dataclass
class Findings:
    """What one walk found; ``unhashed`` holds each entity's entries with the hash filled in."""

    ok: int = 0
    problems: list[AttachmentProblem] = field(default_factory=list)
    lfs_bytes: int = 0
    unhashed: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _head(path: Path) -> bytes:
    with path.open("rb") as handle:
        return handle.read(8192)


def check(vault: Path, schemas: Mapping[str, EntityType]) -> Findings:
    """Walk every entity with attachments and compare each entry with its file."""
    found = Findings()
    for entity in iter_entities(vault, schemas):
        if entity.path is None or entity.uri is None:
            continue
        entries = [dict(e) for e in entity.frontmatter.get("attachments") or [] if isinstance(e, dict)]
        folder = att.attachments_dir(vault / entity.path)
        if not entries and not folder.is_dir():
            continue
        filled: list[dict[str, Any]] = []
        backfill = False
        for entry in entries:
            verdict, checked = _verdict(folder, entry, found)
            filled.append(checked)
            backfill = backfill or verdict == "unhashed"
            if verdict is None:
                found.ok += 1
            else:
                name = str(entry.get("name") or "")
                rel = (folder / name).relative_to(vault).as_posix()
                found.problems.append(AttachmentProblem(entity=entity.uri, name=name, path=rel, verdict=verdict))
        if backfill:
            found.unhashed[entity.uri] = [_ordered(e) for e in filled]
        recorded = {str(e.get("name") or "") for e in entries}
        if folder.is_dir():
            for stray in sorted(p for p in folder.iterdir() if p.is_file() and p.name not in recorded):
                rel = stray.relative_to(vault).as_posix()
                found.problems.append(AttachmentProblem(entity=entity.uri, name=stray.name, path=rel, verdict="unrecorded"))
    return found


def _verdict(folder: Path, entry: dict[str, Any], found: Findings) -> tuple[str | None, dict[str, Any]]:
    """One entry's verdict (None = ok) and the entry, its hash filled in when it had none."""
    name = str(entry.get("name") or "")
    path = folder / name
    if not name or not path.is_file():
        return "missing", entry
    if not att.is_text_name(name):
        found.lfs_bytes += path.stat().st_size
    actual = _sha256(path)
    if entry.get("sha256") is None:
        return "unhashed", {**entry, "sha256": actual}
    if entry["sha256"] != actual:
        return "mismatch", entry
    if att.is_text_name(name) and att.looks_binary(_head(path)):
        return "binary_as_text", entry
    return None, entry


_KEY_ORDER = ("name", "media_type", "size", "sha256", "role")


def _ordered(entry: dict[str, Any]) -> dict[str, Any]:
    """The entry in the manifest's key order, with any other key kept after."""
    return {**{k: entry[k] for k in _KEY_ORDER if k in entry}, **{k: v for k, v in entry.items() if k not in _KEY_ORDER}}


__all__ = ["Findings", "check"]
