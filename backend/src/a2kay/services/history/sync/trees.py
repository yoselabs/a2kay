from __future__ import annotations

from typing import TYPE_CHECKING

import git_porcelain as git
from git_porcelain.tree_merge import MergePath, TreeMerge

from a2kay.services.history.sync import limits

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def merge_tree(vault: Path, ours: str, theirs: str, *, ambient: Mapping[str, str]) -> TreeMerge:
    reader = limits.reader(vault, ambient)
    ours = str(reader.commit(ours))
    reader.read_timeout = limits.remaining("resolving merge commits")
    theirs = str(reader.commit(theirs))
    bases = reader.run(vault, "merge-base", "--all", ours, theirs, timeout=limits.remaining("git merge-base")).out.splitlines()
    if len(bases) != 1:
        msg = "record merge requires exactly one common ancestor"
        raise ValueError(msg)
    try:
        result = reader.try_run(
            vault,
            "-c",
            "merge.renames=false",
            "-c",
            "merge.renormalize=false",
            "merge-tree",
            "--write-tree",
            "-z",
            "--name-only",
            "--no-messages",
            ours,
            theirs,
            timeout=limits.remaining("git merge-tree"),
        )
    except git.GitTimeout as exc:
        msg = f"git merge-tree timed out: {exc}"
        raise git.GitTimeout(msg) from exc
    values = [value for value in result.raw.decode("utf-8", "surrogateescape").split("\0") if value]
    if result.rc not in {0, 1} or not values or (result.rc == 1) != bool(values[1:]):
        msg = f"cannot merge record trees: {result.err}"
        raise ValueError(msg)
    tree, *conflicts = values
    return TreeMerge(bases[0], ours, theirs, tree, {path: MergePath(None, None, None, conflicted=True) for path in conflicts})
