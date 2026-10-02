"""SourceScope: exclusion is decided from the path alone (k-delta-migration D4)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.migration.source_scope import SourceScope

if TYPE_CHECKING:
    from pathlib import Path


def test_patterns_and_built_in_skips(tmp_path: Path) -> None:
    scope = SourceScope(tmp_path, exclude=["Projects/900-*/", "Journals/misc/Secret.md"])
    assert scope.excluded("Projects/900-private/README.md")
    assert scope.excluded("Projects/900-private")
    assert scope.excluded("Journals/misc/Secret.md")
    assert scope.excluded("Researches/180-x/.venv/lib/a.md")
    assert scope.excluded("Researches/180-x/node_modules/a.md")
    assert scope.excluded("Researches/180-x/lib/site-packages/a.md")
    assert not scope.excluded("Projects/901-public/README.md")
    assert not scope.excluded("Journals/misc/Other.md")


def test_files_lists_only_what_is_in_scope(tmp_path: Path) -> None:
    for rel in (
        "Researches/1-a/readme.md",
        "Researches/1-a/.git/x.md",
        "Projects/900-p/README.md",
        "Projects/2-q/README.md",
        "Skills/s.md",
    ):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x", encoding="utf-8")
    scope = SourceScope(tmp_path, exclude=["Projects/900-*/"])
    assert sorted(scope.files(("Researches", "Projects"))) == ["Projects/2-q/README.md", "Researches/1-a/readme.md"]
    assert scope.excluded_count(("Researches", "Projects")) == 1  # .git is not descended at all


def test_an_exclusion_file_is_read_with_comments(tmp_path: Path) -> None:
    rules = tmp_path / "exclude.txt"
    rules.write_text("# private\nProjects/900-*/\n\n", encoding="utf-8")
    scope = SourceScope.from_file(tmp_path, rules)
    assert scope.excluded("Projects/900-x/a.md")
