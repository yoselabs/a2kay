"""One session snapshot: a deterministic tar.zst whose name is its own sha256."""

from __future__ import annotations

import io
import json
import tarfile
from typing import TYPE_CHECKING

import zstandard

from a2kay.packs.agent_sessions.bundle import build_snapshot
from a2kay.packs.agent_sessions.discover import discover_sessions
from tests.packs.agent_sessions._tree import write_file_history, write_session, write_subagent

if TYPE_CHECKING:
    from pathlib import Path


def _only(home: Path):
    (session,) = discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None)
    return session


def test_the_same_session_builds_the_same_bytes_twice(tmp_path: Path) -> None:
    write_session(tmp_path / "h", "s1")
    write_subagent(tmp_path / "h", "s1")
    session = _only(tmp_path / "h")

    first = build_snapshot(session, tmp_path / "out1")
    second = build_snapshot(session, tmp_path / "out2")

    assert first.sha256 == second.sha256
    assert first.path.read_bytes() == second.path.read_bytes()


def test_the_snapshot_holds_every_file_and_a_manifest(tmp_path: Path) -> None:
    home = tmp_path / "h"
    write_session(home, "s1")
    write_subagent(home, "s1")
    write_file_history(home, "s1")
    snapshot = build_snapshot(_only(home), tmp_path / "out")

    with snapshot.path.open("rb") as fh:
        raw = zstandard.ZstdDecompressor().stream_reader(fh).read()
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        names = sorted(tar.getnames())
        manifest = json.loads(tar.extractfile("manifest.json").read())  # type: ignore[union-attr]
        body = tar.extractfile("projects/-Users-robin-Workspaces-acme/s1.jsonl").read()  # type: ignore[union-attr]

    assert names == [
        "file-history/s1/abc123@v1",
        "manifest.json",
        "projects/-Users-robin-Workspaces-acme/s1.jsonl",
        "projects/-Users-robin-Workspaces-acme/s1/subagents/agent-1.jsonl",
    ]
    assert manifest["session"] == "s1"
    assert body == (home / "projects/-Users-robin-Workspaces-acme/s1.jsonl").read_bytes()


def test_a_grown_session_is_a_different_snapshot(tmp_path: Path) -> None:
    home = tmp_path / "h"
    path = write_session(home, "s1")
    before = build_snapshot(_only(home), tmp_path / "a")
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"type":"user","n":9}\n')

    assert build_snapshot(_only(home), tmp_path / "b").sha256 != before.sha256


def test_the_file_name_is_the_hash_of_its_bytes(tmp_path: Path) -> None:
    import hashlib  # noqa: PLC0415 - the check is the point of this test

    write_session(tmp_path / "h", "s1")
    snapshot = build_snapshot(_only(tmp_path / "h"), tmp_path / "out")

    assert hashlib.sha256(snapshot.path.read_bytes()).hexdigest() == snapshot.sha256
    assert snapshot.path.name == f"{snapshot.sha256}.tar.zst"
