from __future__ import annotations

import os
from typing import TYPE_CHECKING, override

import git_porcelain as git
import pytest
from git_porcelain.testing import git as command

from a2kay.core.files import frontmatter_io
from a2kay.services.git_blobs import Blobs
from a2kay.services.history.sync import limits
from a2kay.services.history.sync.reference_cache import ReferenceCache
from a2kay.services.history.sync.selection import Selection
from tests.services.history.sync.test_adapter import write

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from git_porcelain.real import Done


class ObservedBlobs(Blobs):
    def __init__(self, vault: Path, ambient: Mapping[str, str]) -> None:
        super().__init__(vault, ambient)
        self.reads: list[str] = []
        self.targets: set[str] = set()
        self.now = 0.0
        self.advance = False

    def clock(self) -> float:
        return self.now

    @override
    def read(self, oid: str) -> bytes | None:
        result = super().read(oid)
        self.reads.append(oid)
        if self.advance and oid in self.targets:
            self.now = limits.MERGE_SECONDS + 1
        return result


def references(vault: Path, path: str, reads: list[str] | None = None) -> set[str] | None:
    with ObservedBlobs(vault, os.environ) as blobs:
        selected = Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)
        cache = ReferenceCache(vault, selected.schemas)
        found = cache.references(path, selected.trees[0][path][1], blobs)
        cache.save(selected.trees[0])
        if reads is not None:
            reads.extend(blobs.reads)
        return found


def test_unchanged_references_are_not_read_or_parsed_again(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    write(vault, {"Notes/1.md": b"---\ntitle: Holder\n---\n[[note/0002#Part|label]]\n"})
    assert references(vault, "Notes/1.md") == {"note/2"}
    reads: list[str] = []
    oid = command(vault, "rev-parse", "HEAD:Notes/1.md").strip()
    assert references(vault, "Notes/1.md", reads) == {"note/2"}
    assert oid not in reads
    write(vault, {"Notes/1.md": b"[[note/3]]\n"})
    oid = command(vault, "rev-parse", "HEAD:Notes/1.md").strip()
    assert references(vault, "Notes/1.md", reads) == {"note/3"}
    assert reads.count(oid) == 1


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


def test_interrupted_selection_saves_parsed_blobs_for_retry(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    write(vault, {f"Notes/{i}.md": f"[[note/{i + 10}]]\n".encode() for i in range(1, 4)})
    with ObservedBlobs(vault, os.environ) as blobs:
        selected = Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)
        blobs.reads.clear()
        blobs.targets = {oid for path, (_, oid) in selected.trees[0].items() if path.startswith("Notes/")}
        blobs.advance = True
        with limits.bounded(clock=blobs.clock), pytest.raises(TimeoutError, match="selecting reference holders"):
            selected.select_holders("HEAD", {"note/11", "note/12", "note/13"})
        first = blobs.reads[0]
        blobs.now = 0.0
        blobs.advance = False
        selected.selected.clear()
        with limits.bounded(clock=blobs.clock):
            selected.select_holders("HEAD", {"note/11", "note/12", "note/13"})
        assert blobs.reads.count(first) == 1
        assert selected.selected == {"Notes/1.md", "Notes/2.md", "Notes/3.md"}


@pytest.mark.parametrize(
    ("content", "blocks"),
    [
        (b"---\ntitle: [\n---\n[[note/0002#Part|label]]", True),
        (b"---\ntitle: [\n---\n[[Harbor]]", True),
        (b"---\nberth: note/0002\ntitle: [\n---\n", True),
        (b"---\ntitle: [\n---\nHarbor 2 is a place", False),
        (b"---\ntitle: [\n---\nnote/0002 is an example", False),
        (b"---\ntitle: [\n---\nunrelated", False),
    ],
)
def test_broken_frontmatter_only_blocks_old_reference_patterns(clones: tuple[Path, Path], content: bytes, blocks: bool) -> None:
    vault, _ = clones
    path = "Notes/3.md"
    schema = (vault / ".a2kay/ontology/note.yml").read_bytes().replace(b"fields:\n", b"fields:\n  - {name: berth, type: 'link[any]'}\n")
    write(vault, {".a2kay/ontology/note.yml": schema, path: content})
    for _ in range(2):
        with Blobs(vault, os.environ) as blobs:
            selected = Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)
            if blocks:
                with pytest.raises(frontmatter_io.FrontmatterError):
                    selected.select_holders("HEAD", {"note/2", "2", "Harbor"})
            else:
                selected.select_holders("HEAD", {"note/2", "2", "Harbor"})
                assert path not in selected.selected


def test_unparsable_blobs_are_not_parsed_again(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    path = "Notes/3.md"
    write(vault, {path: b"---\ntitle: [\n---\nHarbor 2 is a place\n"})
    reads: list[str] = []
    oid = command(vault, "rev-parse", f"HEAD:{path}").strip()
    assert references(vault, path, reads) is None
    assert reads.count(oid) == 1
    assert references(vault, path, reads) is None
    assert reads.count(oid) == 1


def test_unparsable_reference_verdict_is_not_cached(clones: tuple[Path, Path]) -> None:
    vault, _ = clones
    path = "Notes/3.md"
    write(vault, {path: b"---\ntitle: [\n---\n[[note/0002]]\n"})
    for keys in ({"absent"}, {"note/2"}, {"absent"}):
        with Blobs(vault, os.environ) as blobs:
            selected = Selection.load(vault, ["HEAD"] * 4, blobs, os.environ)
            if keys == {"note/2"}:
                with pytest.raises(frontmatter_io.FrontmatterError):
                    selected.select_holders("HEAD", keys)
            else:
                selected.select_holders("HEAD", keys)
                assert path not in selected.selected


@pytest.mark.parametrize("broken", [(), ("Notes/3.md", "Notes/4.md")])
def test_reference_grep_only_reads_unparsable_paths_once_at_base(
    clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, broken: tuple[str, ...]
) -> None:
    vault, _ = clones
    write(
        vault,
        {"Notes/5.md": b"[[note/2]]\n", **dict.fromkeys(broken, b"---\ntitle: [\n---\nHarbor 2 is a place\n")},
    )
    base = command(vault, "rev-parse", "HEAD").strip()
    write(vault, {"Notes/6.md": b"New tip\n", **dict.fromkeys(broken, b"---\ntitle: [\n---\n[[note/0002]]\n")})
    calls: list[tuple[str, ...]] = []
    real = git.RealRepo.try_run

    def invoke(
        _self: git.RealRepo,
        cwd: Path,
        *args: str,
        pin: bool = True,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Done:
        if args[0] == "grep":
            calls.append(args)
            assert timeout is not None
            assert 0 < timeout <= limits.GIT_SECONDS
        return real(_self, cwd, *args, pin=pin, stdin=stdin, env=env, timeout=timeout)

    monkeypatch.setattr(git.RealRepo, "try_run", invoke)
    for _ in range(2):
        with Blobs(vault, os.environ) as blobs:
            selected = Selection.load(vault, [base] * 4, blobs, os.environ)
            selected.select_holders(base, {"note/2", "2", "Harbor"})
            assert "Notes/5.md" in selected.selected
            assert not set(broken) & selected.selected
    assert len(calls) == (2 if broken else 0)
    for args in calls:
        separator = args.index("--")
        assert args[:5] == ("grep", "-I", "-l", "-z", "-E")
        assert args[separator - 1] == base
        assert set(args[separator + 1 :]) == {f":(literal){path}" for path in broken}
