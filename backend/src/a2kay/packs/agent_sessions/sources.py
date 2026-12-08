"""The folders sessions are read from: this machine's own, and any others the config lists, each recognised by its shape.

A listed folder is never read for content to learn what it is. One ``scandir`` of it (and of ``.claude`` / ``.codex`` inside it)
says: ``projects/`` is a Claude Code home, ``claude-code-sessions/`` is Claude Desktop's metadata, ``archived_sessions/`` or
``sessions/`` (beside no ``projects/``) is a Codex home, and a folder whose children hold ``sessions/`` is an older transcript
repository. A folder that matches none of those is a configuration error and stops the run before any work: a typo must never
mean sessions quietly go unarchived. A folder that cannot be listed, or lists empty (a mount that is not up reads empty), is
*unavailable*: the other sources are archived and the job fails at the end, so the owner is told.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.packs.agent_sessions.discover import Session, discover_sessions

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.config import ArchiveConfig, SourceEntry

_HOMES = (".claude", ".codex")


class SourceError(RuntimeError):
    """Base of what can be wrong with a configured folder."""


class UnrecognisedSourceError(SourceError):
    """The folder lists, but its shape is no session folder, or two sources are one folder: fix the config."""


class UnavailableSourceError(SourceError):
    """A source could not be read this run (not mounted, not there): the rest was archived, and this fails the job."""


@dataclass(frozen=True)
class Source:
    """One machine's folders. ``machine`` is ``None`` for this machine."""

    machine: str | None
    claude_home: Path | None = None
    desktop_dir: Path | None = None
    codex_home: Path | None = None
    seed_dir: Path | None = None

    def roots(self) -> list[Path]:
        return [p for p in (self.claude_home, self.desktop_dir, self.codex_home, self.seed_dir) if p is not None]


def local_source(config: ArchiveConfig) -> Source:
    return Source(None, config.claude_home, config.desktop_dir, config.codex_home, config.seed_dir)


def _listing(path: Path) -> set[str]:
    with os.scandir(path) as entries:
        return {e.name for e in entries}


def _shape(path: Path, kids: set[str]) -> dict[str, Path]:
    """The harness folders ``path`` itself is, from the names directly inside it."""
    found: dict[str, Path] = {}
    if "projects" in kids:
        found["claude_home"] = path
    if "claude-code-sessions" in kids:
        found["desktop_dir"] = path / "claude-code-sessions"
    if "archived_sessions" in kids or ("sessions" in kids and "projects" not in kids):
        found["codex_home"] = path
    if not found and any((path / k / "sessions").is_dir() for k in sorted(kids)):
        found["seed_dir"] = path
    return found


def detect(entry: SourceEntry) -> Source:
    """The :class:`Source` a listed folder is.

    Raises:
        UnavailableSourceError: the folder cannot be listed, or is empty (and ``allow_empty`` is off).
        UnrecognisedSourceError: it lists, and matches no session folder shape.
    """
    path = entry.path
    try:
        kids = _listing(path)
    except OSError as exc:
        msg = f"{path}: cannot be read ({exc.strerror or type(exc).__name__})"
        raise UnavailableSourceError(msg) from exc
    name = entry.name or (path.parent.name if path.name in _HOMES else path.name)
    if not kids:
        if entry.allow_empty:
            return Source(name)
        msg = f"{path}: is empty (a mount that is not up reads empty; set allow_empty if it is meant to be)"
        raise UnavailableSourceError(msg)
    found = _shape(path, kids)
    for home in _HOMES:
        if home in kids:
            try:
                found = {**_shape(path / home, _listing(path / home)), **found}
            except OSError as exc:
                msg = f"{path / home}: cannot be read ({exc.strerror or type(exc).__name__})"
                raise UnavailableSourceError(msg) from exc
    if not found:
        msg = (
            f"{path}: holds no Claude Code, Claude Desktop or Codex folder "
            "(looked for projects/, claude-code-sessions/, sessions/, archived_sessions/, .claude, .codex)"
        )
        raise UnrecognisedSourceError(msg)
    return Source(name, **found)


def resolve(config: ArchiveConfig) -> tuple[list[Source], list[str]]:
    """This machine's source, then each listed one that could be read; the second value names those that could not.

    Raises:
        UnrecognisedSourceError: a listed folder matches no shape, two sources share a name, or two are the same folder.
    """
    sources = [local_source(config)]
    unavailable: list[str] = []
    for entry in config.sources:
        try:
            sources.append(detect(entry))
        except UnavailableSourceError as exc:
            unavailable.append(str(exc))
    names = [s.machine or "" for s in sources[1:]]
    if len(set(names)) != len(names):
        msg = f"two sources are named alike: {sorted(n for n in names if names.count(n) > 1)} (set `name`)"
        raise UnrecognisedSourceError(msg)
    seen: dict[Path, str | None] = {}
    for source in sources:
        for root in source.roots():
            real = root.resolve()
            if real in seen:
                msg = f"{root} is read twice (as {seen[real] or 'this machine'} and {source.machine or 'this machine'})"
                raise UnrecognisedSourceError(msg)
            seen[real] = source.machine
    return sources, unavailable


def discover_all(config: ArchiveConfig) -> tuple[list[Session], list[str]]:
    """Every session of every readable source, newest first, each tagged with its machine; and what could not be read.

    Two machines may hold a session of one id: they stay two sessions (never merged) and are archived apart.
    """
    sources, unavailable = resolve(config)
    sessions: list[Session] = []
    for source in sources:
        found = discover_sessions(
            claude_home=source.claude_home or Path(os.devnull) / "none",
            desktop_dir=source.desktop_dir,
            seed_dir=source.seed_dir,
            codex_home=source.codex_home,
        )
        sessions += found if source.machine is None else [replace(s, machine=source.machine) for s in found]
    return sorted(sessions, key=lambda s: (-s.mtime, s.key)), unavailable
