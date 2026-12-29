from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import git_porcelain as git

from a2kay.core.record_merge import Field, Record, Writer
from a2kay.services.history.side_history import read_sides

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    import pytest


def test_reads_selected_record_snapshots_in_supplied_ancestry_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    early = datetime(2026, 12, 1, 10, tzinfo=UTC)
    late = datetime(2026, 12, 1, 12, tzinfo=UTC)
    author = git.Identity("demo", "demo@example.invalid")
    commits = [
        git.Commit("first", late, author, "first", (("A2kay-Principal", "cli"),), ("note.md", "image.png")),
        git.Commit("second", early, author, "second", (("A2kay-Principal", "job:demo"),), ("note.md", "gone.md")),
    ]
    snapshots = {
        ("base", "note.md"): "---\ntitle: Acme\n---\nOld\n",
        ("first", "note.md"): "---\ntitle: Fabrikam\n---\nOld\n",
        ("first^", "note.md"): "---\ntitle: Acme\n---\nOld\n",
        ("second", "note.md"): "---\ntitle: Fabrikam\n---\nNew\n",
        ("second^", "note.md"): "---\ntitle: Fabrikam\n---\nOld\n",
        ("base", "gone.md"): "---\ntitle: Gone\n---\nNotes\n",
        ("second^", "gone.md"): "---\ntitle: Gone\n---\nNotes\n",
        ("second", "gone.md"): None,
    }
    reads: list[tuple[str, str]] = []

    def show_at(repo: Path, rel: str, rev: str, *, ambient: Mapping[str, str]) -> str | None:
        assert repo == tmp_path
        assert ambient == {}
        reads.append((rev, rel))
        return snapshots[rev, rel]

    monkeypatch.setattr(git, "show_at", show_at)

    sides = read_sides(tmp_path, "base", commits, record_paths={"note.md", "gone.md", "untouched.md"}, ambient={})

    assert sides["note.md"].record == Record({"title": "Fabrikam"}, "New\n")
    assert sides["note.md"].field_times == {"title": late, Field.BODY: early}
    assert sides["note.md"].writers == frozenset({Writer.PERSON, Writer.PAID_JOB})
    assert sides["gone.md"].record is None
    assert set(sides) == {"note.md", "gone.md"}
    assert reads.count(("base", "note.md")) == 1
    assert len(reads) == 10
