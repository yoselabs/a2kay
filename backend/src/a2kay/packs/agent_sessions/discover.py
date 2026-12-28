from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from content_digest import digest_bytes

_UUID_CHARS = 36

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@dataclass(frozen=True)
class SessionFile:
    """One file of a session, as it stood when it was found: ``size`` is what a snapshot reads, no more."""

    path: Path
    arcname: str
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class Session:
    id: str
    slug: str
    files: tuple[SessionFile, ...]
    mtime: float
    source: str = "claude"
    machine: str | None = None

    @property
    def key(self) -> str:
        return self.id if self.machine is None else f"{self.machine}/{self.id}"

    @property
    def fingerprint(self) -> str:
        lines = "".join(f"{f.arcname}\0{f.size}\0{f.mtime_ns}\n" for f in sorted(self.files, key=lambda f: f.arcname))
        return digest_bytes((lines if self.machine is None else f"{self.machine}\n{lines}").encode(), length=16)


def discover_sessions(
    *, claude_home: Path, desktop_dir: Path | None, seed_dir: Path | None, codex_home: Path | None = None
) -> list[Session]:
    found: dict[str, Session] = {}
    projects = [claude_home / "projects", *(sorted(seed_dir.glob("*/sessions")) if seed_dir is not None else [])]
    for root in projects:
        for sid, slug, transcript in _transcripts(root):
            files = _session_files(root, slug, sid, transcript)
            candidate = Session(sid, slug, tuple(files), transcript.stat().st_mtime)
            found[sid] = _merge(found[sid], candidate) if sid in found else candidate
    desktop = _desktop_records(desktop_dir)
    sessions = [_with_extras(s, claude_home, desktop.get(s.id, [])) for s in found.values()]
    for candidate in _codex_sessions(codex_home):
        held = next((i for i, s in enumerate(sessions) if s.id == candidate.id), None)
        if held is None:
            sessions.append(candidate)
        else:
            sessions[held] = _merge(sessions[held], candidate)
    return sorted(sessions, key=lambda s: (-s.mtime, s.id))


def _merge(held: Session, other: Session) -> Session:
    first, second = (other, held) if other.files[0].size > held.files[0].size else (held, other)
    have = {f.arcname for f in first.files}
    return Session(first.id, first.slug, (*first.files, *(f for f in second.files if f.arcname not in have)), first.mtime, first.source)


def _transcripts(projects: Path) -> Iterator[tuple[str, str, Path]]:
    if not projects.is_dir():
        return
    for slug_dir in sorted(p for p in projects.iterdir() if p.is_dir()):
        for transcript in sorted(slug_dir.glob("*.jsonl")):
            yield transcript.stem, slug_dir.name, transcript


def _session_files(projects: Path, slug: str, sid: str, transcript: Path) -> list[SessionFile]:
    files = [_file(transcript, f"projects/{slug}/{transcript.name}")]
    folder = projects / slug / sid
    if folder.is_dir():
        files += [_file(p, f"projects/{slug}/{sid}/{p.relative_to(folder).as_posix()}") for p in _tree(folder)]
    return files


def _with_extras(session: Session, claude_home: Path, desktop: list[Path]) -> Session:
    extras: list[SessionFile] = []
    history = claude_home / "file-history" / session.id
    if history.is_dir():
        extras += [_file(p, f"file-history/{session.id}/{p.relative_to(history).as_posix()}") for p in _tree(history)]
    extras += [_file(p, f"desktop/{p.name}") for p in desktop]
    return Session(session.id, session.slug, (*session.files, *extras), session.mtime, session.source)


def _desktop_records(desktop_dir: Path | None) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    if desktop_dir is None or not desktop_dir.is_dir():
        return out
    for path in sorted(desktop_dir.rglob("local_*.json")):
        try:
            sid: object = json.loads(path.read_text(encoding="utf-8")).get("cliSessionId")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(sid, str) and sid:
            out.setdefault(sid, []).append(path)
    return out


def _codex_sessions(codex_home: Path | None) -> Iterator[Session]:
    if codex_home is None:
        return
    found: dict[str, Session] = {}
    places = (("sessions", "rollout-*.jsonl"), ("sessions", "rollout-*.jsonl.zst"), ("archived_sessions", "rollout-*.jsonl.zst"))
    for folder, pattern in places:
        root = codex_home / folder
        if not root.is_dir():
            continue
        for path in sorted(root.rglob(pattern)):
            sid = path.name.removesuffix(".zst").removesuffix(".jsonl")[-_UUID_CHARS:]
            file = _file(path, f"codex/{folder}/{path.relative_to(root).as_posix()}")
            candidate = Session(sid, "codex", (file,), path.stat().st_mtime, "codex")
            found[sid] = _merge(found[sid], candidate) if sid in found else candidate
    yield from found.values()


def _tree(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.is_file())


def _file(path: Path, arcname: str) -> SessionFile:
    stat = path.stat()
    return SessionFile(path, arcname, stat.st_size, stat.st_mtime_ns)
