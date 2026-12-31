from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

import git_porcelain as git
import pytest
from git_porcelain.testing import git as command

from a2kay.core.files import frontmatter_io
from a2kay.services.git_blobs import Blobs
from a2kay.services.history.sync import limits, snapshots
from a2kay.services.history.sync.selection import Selection
from tests.services.history.sync.test_adapter import counted, write
from tests.services.history.sync.test_reference_cache import ObservedBlobs

if TYPE_CHECKING:
    from pathlib import Path


SCHEMA = b"name: note\nwhen_to_use: Demo notes\nid: {type: given}\nfile_pattern: Notes/{slug}.md\nshape: leaf\n"


def load(vault: Path) -> Selection:
    with Blobs(vault, os.environ) as blobs:
        return Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)


def seed(vault: Path, records: dict[str, bytes]) -> None:
    write(vault, {".a2kay/ontology/note.yml": SCHEMA, **records})


def cache_path(vault: Path) -> Path:
    directory = git.git_dir(vault)
    assert directory is not None
    return directory / "record-merge-identities.json"


def test_second_load_neither_parses_nor_reads_seen_record_blobs(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    vault, _ = clones
    data = b"---\nid: 42\n---\nHarbor\n"
    seed(vault, {"Notes/harbor.md": data})
    first = load(vault)
    saved = cache_path(vault).read_bytes()
    inode = cache_path(vault).stat().st_ino
    parsed = counted(monkeypatch, frontmatter_io, "parse", frontmatter_io.parse)
    read = counted(monkeypatch, Blobs, "read", Blobs.read)

    second = load(vault)

    assert second.indexes == first.indexes
    assert not parsed
    assert len(read) == 1
    assert cache_path(vault).read_bytes() == saved
    assert cache_path(vault).stat().st_ino == inode


@pytest.mark.parametrize(
    "data",
    [
        b"---\nid: 42\n---\nNumeric\n",
        b"---\ntype: other\nid: custom\n---\nDeclared\n",
        b"---\nid: null\n---\nAbsent\n",
        b"---\nid: true\n---\nBoolean\n",
        b"---\nid: 1.5\n---\nFloat\n",
        b"---\ntype: [one, two]\n---\nList\n",
        b"---\ntype: {one: two}\n---\nMapping\n",
        b"---\nid: 2026-12-30\n---\nDate\n",
        b"\0binary",
        b"\xffundecodable",
    ],
)
def test_cached_and_uncached_identities_agree(clones: tuple[Path, Path], data: bytes) -> None:
    vault, _ = clones
    seed(vault, {"Notes/harbor.md": data, ".a2kay/ontology/other.yml": SCHEMA.replace(b"name: note", b"name: other")})
    first = load(vault)
    second = load(vault)
    expected = snapshots.identity("Notes/harbor.md", data, second.schemas)
    assert expected is not None
    assert first.indexes == second.indexes
    assert second.indexes[0][expected.uri.anchor] == "Notes/harbor.md"


@pytest.mark.parametrize("content", ["{", '{"version": 999, "blobs": {}}', '{"version": 1, "blobs": []}', "\xff"])
def test_unreadable_cache_is_empty(clones: tuple[Path, Path], content: str) -> None:
    vault, _ = clones
    seed(vault, {"Notes/harbor.md": b"---\nid: 42\n---\nHarbor\n"})
    cache_path(vault).write_bytes(content.encode("latin-1"))

    selected = load(vault)

    assert selected.indexes[0]["note/42"] == "Notes/harbor.md"
    assert json.loads(cache_path(vault).read_text())["version"] == 1


def test_new_cache_entries_drop_oids_outside_the_merge(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    seed(vault, {"Notes/harbor.md": b"---\nid: 42\n---\nHarbor\n"})
    old = load(vault).trees[0]["Notes/harbor.md"][1]
    write(vault, {"Notes/harbor.md": b"---\nid: 43\n---\nPier\n"})

    selected = load(vault)

    current = json.loads(cache_path(vault).read_text())["blobs"]
    assert current
    assert old not in current
    assert selected.trees[0]["Notes/harbor.md"][1] in current
    assert selected.indexes[0]["note/43"] == "Notes/harbor.md"


@pytest.mark.parametrize("value", ["true", "1.5", "[one, two]", "{one: two}", "2026-12-30"])
def test_non_json_identity_fields_are_parsed_again(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    vault, _ = clones
    seed(vault, {"Notes/harbor.md": f"---\ntype: {value}\n---\nHarbor\n".encode()})
    load(vault)
    parsed = counted(monkeypatch, frontmatter_io, "parse", frontmatter_io.parse)

    load(vault)

    assert len(parsed) == 1


def test_schema_changes_reuse_fields_and_recompute_identity(clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    vault, _ = clones
    seed(vault, {"Notes/harbor.md": b"---\ntype: other\nid: 42\n---\nHarbor\n"})
    assert load(vault).indexes[0]["note/42"] == "Notes/harbor.md"
    write(vault, {".a2kay/ontology/other.yml": SCHEMA.replace(b"name: note", b"name: other")})
    parsed = counted(monkeypatch, frontmatter_io, "parse", frontmatter_io.parse)

    assert load(vault).indexes[0]["other/42"] == "Notes/harbor.md"
    assert not parsed


def test_parse_failure_is_not_cached(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    seed(vault, {"Notes/harbor.md": b"---\nid: [\n---\nHarbor\n"})
    for _ in range(2):
        with pytest.raises(frontmatter_io.FrontmatterError):
            load(vault)
        assert not cache_path(vault).exists()


def test_failed_cache_write_is_logged_and_ignored(clones: tuple[Path, Path], caplog: pytest.LogCaptureFixture) -> None:
    vault, _ = clones
    seed(vault, {"Notes/harbor.md": b"---\nid: 42\n---\nHarbor\n"})
    cache_path(vault).mkdir()

    assert load(vault).indexes[0]["note/42"] == "Notes/harbor.md"
    assert "identity cache" in caplog.text
    assert str(vault) not in caplog.text
    assert "IsADirectoryError:" not in caplog.text


def test_interrupted_identity_scan_saves_progress_for_retry(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    seed(vault, {f"Notes/harbor-{i}.md": f"---\nid: {i}\n---\nHarbor\n".encode() for i in range(2, 5)})
    with ObservedBlobs(vault, os.environ) as blobs:
        blobs.targets = {command(vault, "rev-parse", f"HEAD:Notes/harbor-{i}.md").strip() for i in range(2, 5)}
        blobs.advance = True
        with limits.bounded(clock=blobs.clock), pytest.raises(TimeoutError, match="indexing merge identities"):
            Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)
        first = next(oid for oid in blobs.reads if oid in blobs.targets)
        blobs.now = 0.0
        blobs.advance = False
        with limits.bounded(clock=blobs.clock):
            selected = Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)
        assert blobs.reads.count(first) == 1
        assert {"note/2", "note/3", "note/4"} <= selected.indexes[0].keys()
