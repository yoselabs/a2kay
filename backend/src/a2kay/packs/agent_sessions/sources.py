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
    pass


class UnrecognisedSourceError(SourceError):
    pass


class UnavailableSourceError(SourceError):
    pass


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


def resolve(config: ArchiveConfig, *, unavailable_machines: set[str] | None = None) -> tuple[list[Source], list[str]]:
    sources = [local_source(config)]
    unavailable: list[str] = []
    for entry in config.sources:
        try:
            sources.append(detect(entry))
        except UnavailableSourceError as exc:
            unavailable.append(str(exc))
            if unavailable_machines is not None:
                unavailable_machines.add(entry.name or (entry.path.parent.name if entry.path.name in _HOMES else entry.path.name))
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


def discover_all(config: ArchiveConfig, *, unavailable_machines: set[str] | None = None) -> tuple[list[Session], list[str]]:
    sources, unavailable = resolve(config, unavailable_machines=unavailable_machines)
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
