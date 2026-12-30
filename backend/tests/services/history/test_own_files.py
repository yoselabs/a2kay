from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import git as command

from a2kay.services.history.commits import GitHistory
from a2kay.services.history.own_files import fault, sound, unfinished_merge

if TYPE_CHECKING:
    from pathlib import Path

MARKED = b'{\n<<<<<<< HEAD\n  "note": 1\n=======\n  "note": 2\n>>>>>>> origin/main\n}\n'


@pytest.mark.parametrize(
    ("rel", "data", "refused"),
    [
        (".a2kay/retired-ids.json", MARKED, True),
        (".a2kay/retired-ids.json", b'{"note": ', True),
        (".a2kay/ontology/note.yml", b"a: [", True),
        (".a2kay/retired-ids.json", b'{"note": 2}\n', False),
        ("Notes/1.md", b"<<<<<<< HEAD\nmine\n=======\ntheirs\n>>>>>>> origin/main\n", True),
        ("Notes/1.md", b"How git marks a clash:\n<<<<<<< ours\n>>>>>>> theirs\n", False),
    ],
)
def test_names_a_file_that_must_not_be_committed(tmp_path: Path, rel: str, data: bytes, refused: bool) -> None:
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

    assert (fault(tmp_path, rel) is not None) is refused


def test_a_broken_own_file_stays_uncommitted_while_the_rest_is_committed(tmp_path: Path) -> None:
    command(tmp_path, "init", "-q")
    (tmp_path / ".a2kay").mkdir()
    (tmp_path / ".a2kay/retired-ids.json").write_bytes(b'{"note": 1}\n')
    command(tmp_path, "add", "-A")
    command(tmp_path, "commit", "-qm", "seed")
    (tmp_path / ".a2kay/retired-ids.json").write_bytes(MARKED)
    (tmp_path / "note.md").write_bytes(b"kept\n")
    history = GitHistory(tmp_path)

    result = history.record_dirty("external edit", principal="fs", select=lambda _entry: True)

    assert result.commit is not None
    assert command(tmp_path, "show", "--name-only", "--format=").split() == ["note.md"]
    assert history.health().refused == (".a2kay/retired-ids.json",)
    held = unfinished_merge(tmp_path)
    assert held is not None
    assert held.conflicted == (".a2kay/retired-ids.json",)


def test_refused_files_are_counted_without_logging_names(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    rel = "Projects/hidden-harbor/private-note.md"
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    path.write_bytes(MARKED)
    refused: dict[str, None] = {}

    assert sound(tmp_path, [rel], refused) == []
    assert list(refused) == [rel]
    assert "refused to commit" in caplog.text
    assert rel not in caplog.text
    assert "hidden-harbor" not in caplog.text
