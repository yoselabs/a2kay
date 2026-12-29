from __future__ import annotations

import os
from functools import partial
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import git_porcelain as git
from atomic_io import atomic_write_bytes, atomic_write_text
from pydantic import BaseModel, ConfigDict

from a2kay.services.history.sync import adapter
from a2kay.services.history.sync.trees import merge_tree

if TYPE_CHECKING:
    from pathlib import Path

    from git_porcelain.tree_merge import TreeMerge

JOURNAL = "record-merge-recovery"
REASON = "record-merge-recovery-reason"
MERGE_FILES = ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "AUTO_MERGE")


class SavedFile(BaseModel):
    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")
    data: bytes | None = None
    mode: int = 0
    symlink: bool = False

    @classmethod
    def read(cls, path: Path) -> SavedFile:
        if path.is_symlink():
            return cls(data=os.fsencode(path.readlink()), symlink=True)
        if path.is_file():
            return cls(data=path.read_bytes(), mode=path.stat().st_mode & 0o777)
        if path.exists():
            msg = f"uncommitted directory obstructs record recovery: {path.name}"
            raise ValueError(msg)
        return cls()

    def write(self, path: Path) -> None:
        if self.data is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            path.unlink()
        if self.symlink:
            path.unlink(missing_ok=True)
            path.symlink_to(os.fsdecode(self.data))
        else:
            atomic_write_bytes(path, self.data)
            path.chmod(self.mode)


class Recovery(BaseModel):
    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")
    ours: str
    target: str
    index: bytes
    files: dict[str, SavedFile]


def resume(vault: Path) -> git.MergeResult | None:
    directory = git.git_dir(vault)
    if directory is None or not (directory / JOURNAL).exists():
        return None
    journal = Recovery.model_validate_json((directory / JOURNAL).read_bytes())
    current = git.head(vault, ambient=os.environ)
    if current == journal.target:
        _cleanup(directory)
        return git.MergeResult("merged", changed=tuple(journal.files))
    if current != journal.ours:
        msg = "HEAD changed during old merge recovery; recovery journal retained"
        raise ValueError(msg)
    for path, saved in journal.files.items():
        saved.write(vault / path)
    atomic_write_bytes(directory / "index", journal.index)
    (directory / JOURNAL).unlink()
    return None


def finish(vault: Path) -> git.MergeResult:
    directory = git.git_dir(vault)
    if directory is None:
        return git.MergeResult("blocked", error="old merge has no git directory")
    try:
        if (recovered := resume(vault)) is not None:
            return recovered
        merged = merge_tree(vault, "HEAD", (directory / "MERGE_HEAD").read_text().strip(), ambient=os.environ)
        _verify(vault, merged, _expected(vault))
        (directory / REASON).unlink(missing_ok=True)
        return adapter.resolve(vault, merged, partial(_advance, conflicted=set(merged.paths)))
    except (OSError, ValueError, git.GitError) as exc:
        if (recovered := resume(vault)) is not None:
            return recovered
        reason = f"old merge recovery kept locked: {exc}"
        atomic_write_text(directory / REASON, reason)
        return git.MergeResult("conflict", conflicted=tuple(git.unmerged_paths(vault, ambient=os.environ)), error=reason)


def _expected(vault: Path) -> git.Tree:
    expected = git.RealRepo(vault, ambient=os.environ).tree("AUTO_MERGE")
    if expected is None:
        msg = "Git's original conflict output (AUTO_MERGE) is unavailable; cannot prove files are unedited"
        raise ValueError(msg)
    return expected


def _verify(
    vault: Path, merged: TreeMerge, expected: git.Tree, conflicted: set[str] | None = None, touched: set[str] | None = None
) -> None:
    reader = git.RealRepo(vault, ambient=os.environ)
    original = reader.tree(merged.ours)
    if original is None:
        msg = "cannot read original HEAD"
        raise ValueError(msg)
    conflicted = set(merged.paths) if conflicted is None else conflicted
    if set(git.unmerged_paths(vault, ambient=os.environ)) != conflicted:
        msg = "the conflicted index has edits or staged resolutions"
        raise ValueError(msg)
    protected = conflicted | {path for path, entry in expected.files.items() if original.files.get(path) != entry}
    protected.update(set(original.files) - expected.files.keys())
    protected.update(touched or ())
    _unedited(vault, protected, expected)
    entries = reader.run(vault, "ls-files", "--stage", "-z").out.split("\0")
    originals = {str(stage): reader.tree(revision) for stage, revision in enumerate((merged.base, merged.ours, merged.theirs), 1)}
    expected_stages = {
        (stage, path, *tree.files[path]) for stage, tree in originals.items() if tree is not None for path in conflicted & tree.files.keys()
    }
    actual_stages: set[tuple[str, str, str, str]] = set()
    for line in filter(None, entries):
        metadata, path = line.split("\t", 1)
        mode, oid, stage = metadata.split()
        if path in protected and stage == "0" and expected.files.get(path) != (mode, oid):
            msg = f"staged edits to a cleanly merged file: {path}"
            raise ValueError(msg)
        if stage != "0":
            actual_stages.add((stage, path, mode, oid))
    if actual_stages != expected_stages:
        msg = "edits to the conflicted index stages"
        raise ValueError(msg)
    indexed = {line.split("\t", 1)[1] for line in filter(None, entries)}
    if missing := protected & expected.files.keys() - indexed:
        msg = f"staged deletions of merged files: {', '.join(sorted(missing))}"
        raise ValueError(msg)


def _unedited(vault: Path, paths: set[str], expected: git.Tree) -> None:
    reader = git.RealRepo(vault, ambient=os.environ)
    with TemporaryDirectory(prefix="a2kay-merge-check-") as folder:
        isolated = {"GIT_INDEX_FILE": str(vault / folder / "index")}
        reader.run(vault, "-c", "core.sparseCheckout=false", "read-tree", str(expected.sha), env=isolated)
        changed = set(
            reader.run(
                vault,
                "-c",
                "core.filemode=true",
                "diff",
                "--no-ext-diff",
                "--no-textconv",
                "--name-only",
                "-z",
                str(expected.sha),
                "--",
                env=isolated,
            ).out.split("\0")
        )
    for path in paths:
        parents = (parent for parent in (vault / path).parents if parent != vault and parent.is_relative_to(vault))
        if any(parent.is_symlink() or parent.is_file() for parent in parents):
            msg = f"uncommitted path obstructs record recovery: {path}"
            raise ValueError(msg)
        obstructed = path not in expected.files and ((vault / path).exists() or (vault / path).is_symlink())
        if path in changed or obstructed:
            msg = f"uncommitted edits differ from Git's original merge output: {path}"
            raise ValueError(msg)


def _advance(vault: Path, merged: TreeMerge, sha: str, *, conflicted: set[str]) -> None:
    directory = git.git_dir(vault)
    reader = git.RealRepo(vault, ambient=os.environ)
    expected, final = _expected(vault), reader.tree(sha)
    if directory is None or final is None:
        msg = "cannot read prepared record merge"
        raise ValueError(msg)
    touched = set(merged.paths) | {
        path for path in expected.files.keys() | final.files.keys() if expected.files.get(path) != final.files.get(path)
    }
    _unedited(vault, touched, expected)
    _verify(vault, merged, expected, conflicted, touched)
    journal = Recovery(
        ours=merged.ours,
        target=sha,
        index=(directory / "index").read_bytes(),
        files={path: SavedFile.read(vault / path) for path in touched},
    )
    atomic_write_text(directory / JOURNAL, journal.model_dump_json())
    _checkout(vault, final, touched)
    _publish(vault, merged, sha)
    _cleanup(directory)


def _checkout(vault: Path, final: git.Tree, touched: set[str]) -> None:
    index = [f"0 {'0' * 40}\t{path}\0" for path in sorted(touched, reverse=True)]
    for path in sorted(touched & final.files.keys()):
        mode, oid = final.files[path]
        if mode not in {"100644", "100755", "120000"}:
            msg = f"unsupported record recovery mode: {path}: {mode}"
            raise ValueError(msg)
        index.append(f"{mode} {oid}\t{path}\0")
    directory = git.git_dir(vault)
    if directory is None:
        msg = "cannot locate recovery index"
        raise ValueError(msg)
    with TemporaryDirectory(prefix="record-recovery-index-", dir=directory) as folder:
        isolated = directory / folder / "index"
        atomic_write_bytes(isolated, (directory / "index").read_bytes())
        git.RealRepo(vault, ambient=os.environ).run(
            vault, "update-index", "-z", "--index-info", stdin="".join(index), env={"GIT_INDEX_FILE": str(isolated)}
        )
        for path in sorted(touched - final.files.keys(), reverse=True):
            SavedFile().write(vault / path)
        git.RealRepo(vault, ambient=os.environ).run(
            vault,
            "checkout-index",
            "--force",
            "-z",
            "--stdin",
            stdin="".join(path + "\0" for path in sorted(touched & final.files.keys())),
            env={"GIT_INDEX_FILE": str(isolated)},
        )
        atomic_write_bytes(directory / "index", isolated.read_bytes())


def _publish(vault: Path, merged: TreeMerge, sha: str) -> None:
    git.RealRepo(vault, ambient=os.environ).run(vault, "update-ref", "-m", "sync: recover old merge", "HEAD", sha, merged.ours)


def _cleanup(directory: Path) -> None:
    for name in (*MERGE_FILES, REASON, "record-merge-owner"):
        (directory / name).unlink(missing_ok=True)
    (directory / JOURNAL).unlink(missing_ok=True)
