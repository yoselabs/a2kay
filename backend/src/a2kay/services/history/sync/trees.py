from __future__ import annotations

from typing import TYPE_CHECKING

import git_porcelain as git
from git_porcelain.tree_merge import MergePath, TreeMerge

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def merge_tree(vault: Path, ours: str, theirs: str, *, ambient: Mapping[str, str]) -> TreeMerge:
    reader = git.RealRepo(vault, ambient=ambient)
    ours, theirs = str(reader.commit(ours)), str(reader.commit(theirs))
    bases = reader.run(vault, "merge-base", "--all", ours, theirs).out.splitlines()
    if len(bases) != 1:
        msg = "record merge requires exactly one common ancestor"
        raise ValueError(msg)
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
    )
    values = [value for value in result.raw.decode("utf-8", "surrogateescape").split("\0") if value]
    if result.rc not in {0, 1} or not values or (result.rc == 1) != bool(values[1:]):
        msg = f"cannot merge record trees: {result.err}"
        raise ValueError(msg)
    tree, *conflicts = values
    return TreeMerge(bases[0], ours, theirs, tree, {path: MergePath(None, None, None, conflicted=True) for path in conflicts})
