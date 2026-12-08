"""Which folders are read: this machine's own and the listed ones, each recognised by its shape; and how a lost one is told."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.packs.agent_sessions.config import ArchiveConfig, SourceEntry
from a2kay.packs.agent_sessions.sources import UnavailableSourceError, UnrecognisedSourceError, detect, discover_all, resolve
from tests.packs.agent_sessions._tree import codex_id, write_codex, write_desktop, write_session

if TYPE_CHECKING:
    from pathlib import Path


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    return path


def _config(tmp_path: Path, *sources: SourceEntry) -> ArchiveConfig:
    return ArchiveConfig(
        claude_home=tmp_path / "h", desktop_dir=tmp_path / "d", codex_home=tmp_path / "c", state_dir=tmp_path / "s", sources=list(sources)
    )


@pytest.mark.parametrize(
    ("inside", "field"),
    [
        ("projects/-x/s.jsonl", "claude_home"),
        ("claude-code-sessions/o/a/local_1.json", "desktop_dir"),
        ("archived_sessions/a.jsonl", "codex_home"),
        ("sessions/2026/11/25/rollout.jsonl", "codex_home"),
        ("pix/sessions/-x/s.jsonl", "seed_dir"),
    ],
)
def test_a_folder_is_recognised_by_the_names_directly_inside_it(tmp_path: Path, inside: str, field: str) -> None:
    _touch(tmp_path / "vm" / inside)

    source = detect(SourceEntry(path=tmp_path / "vm"))

    assert getattr(source, field) is not None
    assert source.machine == "vm"


def test_sessions_beside_a_projects_folder_is_not_a_codex_home(tmp_path: Path) -> None:
    _touch(tmp_path / "vm" / "projects" / "p" / "s.jsonl")
    _touch(tmp_path / "vm" / "sessions" / "x")

    source = detect(SourceEntry(path=tmp_path / "vm"))

    assert (source.claude_home, source.codex_home) == (tmp_path / "vm", None)


def test_a_machine_home_is_read_through_its_dot_folders_and_named_for_itself(tmp_path: Path) -> None:
    _touch(tmp_path / "pix" / ".claude" / "projects" / "-x" / "s.jsonl")
    _touch(tmp_path / "pix" / ".codex" / "sessions" / "2026" / "r.jsonl")

    source = detect(SourceEntry(path=tmp_path / "pix"))

    assert (source.machine, source.claude_home, source.codex_home) == ("pix", tmp_path / "pix" / ".claude", tmp_path / "pix" / ".codex")


def test_a_dot_folder_is_named_for_the_machine_above_it_and_a_given_name_wins(tmp_path: Path) -> None:
    _touch(tmp_path / "pix" / ".claude" / "projects" / "-x" / "s.jsonl")

    assert detect(SourceEntry(path=tmp_path / "pix" / ".claude")).machine == "pix"
    assert detect(SourceEntry(path=tmp_path / "pix" / ".claude", name="old-laptop")).machine == "old-laptop"


def test_a_folder_of_no_known_shape_is_refused(tmp_path: Path) -> None:
    _touch(tmp_path / "notes" / "todo.txt")

    with pytest.raises(UnrecognisedSourceError, match="holds no Claude Code"):
        detect(SourceEntry(path=tmp_path / "notes"))


def test_a_missing_folder_is_unavailable_and_so_is_an_empty_one_unless_allowed(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()

    with pytest.raises(UnavailableSourceError, match="cannot be read"):
        detect(SourceEntry(path=tmp_path / "missing"))
    with pytest.raises(UnavailableSourceError, match="is empty"):
        detect(SourceEntry(path=tmp_path / "empty"))
    assert detect(SourceEntry(path=tmp_path / "empty", allow_empty=True)).roots() == []


def test_an_unavailable_source_is_listed_and_the_rest_is_still_found(tmp_path: Path) -> None:
    config = _config(tmp_path, SourceEntry(path=tmp_path / "gone"))
    write_session(tmp_path / "h", "s1")

    sessions, unavailable = discover_all(config)

    assert [s.id for s in sessions] == ["s1"]
    assert len(unavailable) == 1
    assert "gone" in unavailable[0]


def test_two_sources_of_one_name_are_refused(tmp_path: Path) -> None:
    for parent in ("a", "b"):
        _touch(tmp_path / parent / "pix" / "projects" / "-x" / "s.jsonl")

    with pytest.raises(UnrecognisedSourceError, match="named alike"):
        resolve(_config(tmp_path, SourceEntry(path=tmp_path / "a" / "pix"), SourceEntry(path=tmp_path / "b" / "pix")))


def test_a_folder_read_twice_is_refused_whether_by_link_or_by_listing(tmp_path: Path) -> None:
    write_session(tmp_path / "h", "s1")
    (tmp_path / "alias").symlink_to(tmp_path / "h")

    with pytest.raises(UnrecognisedSourceError, match="read twice"):
        resolve(_config(tmp_path, SourceEntry(path=tmp_path / "alias")))


def test_sessions_carry_their_machine_and_one_id_on_two_machines_stays_two(tmp_path: Path) -> None:
    write_session(tmp_path / "h", "s1")
    write_session(tmp_path / "vm" / ".claude", "s1")
    write_codex(tmp_path / "vm" / ".codex", codex_id(1))
    write_desktop(tmp_path / "d", "s1")

    sessions, _ = discover_all(_config(tmp_path, SourceEntry(path=tmp_path / "vm")))

    assert sorted(s.key for s in sessions) == sorted(["s1", "vm/s1", f"vm/{codex_id(1)}"])
    own, theirs = (next(s for s in sessions if s.key == k) for k in ("s1", "vm/s1"))
    assert own.fingerprint != theirs.fingerprint
