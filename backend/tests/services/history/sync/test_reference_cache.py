from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from a2kay.core.files import frontmatter_io
from a2kay.services.git_blobs import Blobs
from a2kay.services.history.sync import limits, snapshots
from a2kay.services.history.sync.reference_cache import ReferenceCache
from a2kay.services.history.sync.selection import Selection
from tests.services.history.sync.test_adapter import counted, write

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType


def references(vault: Path, path: str) -> set[str]:
    with Blobs(vault, os.environ) as blobs:
        selected = Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)
        cache = ReferenceCache(vault, selected.schemas)
        found = cache.references(path, selected.trees[0][path][1], blobs)
        cache.save(selected.trees[0])
        return found


def test_unchanged_references_are_not_read_or_parsed_again(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    vault, _ = clones
    write(vault, {"Notes/1.md": b"---\ntitle: Holder\n---\n[[note/0002#Part|label]]\n"})
    assert references(vault, "Notes/1.md") == {"note/2"}
    parsed = counted(monkeypatch, snapshots, "references", snapshots.references)
    assert references(vault, "Notes/1.md") == {"note/2"}
    assert not parsed
    write(vault, {"Notes/1.md": b"[[note/3]]\n"})
    assert references(vault, "Notes/1.md") == {"note/3"}
    assert len(parsed) == 1


@pytest.mark.parametrize("corrupt", ["{", '{"version":999}', '{"paths":[]}'])
def test_invalid_reference_cache_is_rebuilt(clones: tuple[Path, Path], corrupt: str) -> None:
    vault, _ = clones
    write(vault, {"Notes/1.md": b"[[note/2]]\n"})
    (vault / ".git/record-merge-references.json").write_text(corrupt, encoding="utf-8")
    assert references(vault, "Notes/1.md") == {"note/2"}


def test_schema_changes_recompute_reference_fields(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    write(vault, {"Notes/1.md": b"---\ntitle: Holder\nberth: [note/2]\n---\n"})
    assert references(vault, "Notes/1.md") == set()
    schema = (
        (vault / ".a2kay/ontology/note.yml").read_bytes().replace(b"fields:\n", b"fields:\n  - {name: berth, type: 'set[link[any]]'}\n")
    )
    write(vault, {".a2kay/ontology/note.yml": schema})
    assert references(vault, "Notes/1.md") == {"note/2"}


def test_identical_blobs_at_different_paths_use_their_own_schema(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    schema = (
        (vault / ".a2kay/ontology/note.yml").read_bytes().replace(b"fields:\n", b"fields:\n  - {name: about, type: 'set[link[any]]'}\n")
    )
    content = b"---\ntitle: Holder\nabout: [note/2]\n---\n"
    write(vault, {".a2kay/ontology/note.yml": schema, "Notes/1.md": content, "unplaced.md": content})
    assert references(vault, "Notes/1.md") == {"note/2"}
    assert references(vault, "unplaced.md") == set()


def test_reference_cache_write_failure_keeps_exact_selection(clones: tuple[Path, Path], caplog: pytest.LogCaptureFixture) -> None:
    vault, _ = clones
    write(vault, {"Notes/1.md": b"[[note/2]]\n"})
    (vault / ".git/record-merge-references.json").mkdir()
    assert references(vault, "Notes/1.md") == {"note/2"}
    assert "reference cache" in caplog.text


def test_cached_names_preserve_resolution_case_and_internal_whitespace(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    write(vault, {"Notes/1.md": b"[[  Harbor  ]] [[harbor]] [[Harbor  Quay]] [[Harbor Quay]]\n"})
    expected = {"Harbor", "harbor", "Harbor  Quay", "Harbor Quay"}
    assert references(vault, "Notes/1.md") == expected
    assert references(vault, "Notes/1.md") == expected


def test_interrupted_selection_saves_parsed_blobs_for_retry(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    vault, _ = clones
    write(vault, {f"Notes/{i}.md": f"[[note/{i + 10}]]\n".encode() for i in range(1, 4)})
    with Blobs(vault, os.environ) as blobs:
        selected = Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)
        now = [0.0]
        parsed: list[str] = []
        real = snapshots.references

        def parse(path: str, data: bytes, schemas: Mapping[str, EntityType]) -> set[str]:
            parsed.append(path)
            result = real(path, data, schemas)
            if len(parsed) == 1:
                now[0] = limits.MERGE_SECONDS + 1
            return result

        monkeypatch.setattr(limits, "monotonic", lambda: now[0])
        monkeypatch.setattr(snapshots, "references", parse)
        with limits.bounded(), pytest.raises(TimeoutError, match="selecting reference holders"):
            selected.select_holders({"note/11", "note/12", "note/13"})
        first = parsed[0]
        now[0] = 0.0
        selected.selected.clear()
        with limits.bounded():
            selected.select_holders({"note/11", "note/12", "note/13"})
        assert parsed.count(first) == 1
        assert selected.selected == {"Notes/1.md", "Notes/2.md", "Notes/3.md"}


@pytest.mark.parametrize("mention", [b"note/0002", b"hArBoR", b"unrelated"])
def test_broken_frontmatter_only_blocks_matching_keys(clones: tuple[Path, Path], mention: bytes) -> None:
    vault, _ = clones
    path = "Notes/3.md"
    write(vault, {path: b"---\ntitle: [\n---\n" + mention})
    with Blobs(vault, os.environ) as blobs:
        selected = Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)
        cache = ReferenceCache(vault, selected.schemas)
        oid = selected.trees[0][path][1]
        assert cache.references(path, oid, blobs, candidates={"absent"}) == set()
        cache.save(selected.trees[0])
        if mention == b"unrelated":
            selected.select_holders({"note/2", "Harbor"})
            assert path not in selected.selected
        else:
            with pytest.raises(frontmatter_io.FrontmatterError):
                selected.select_holders({"note/2", "Harbor"})
