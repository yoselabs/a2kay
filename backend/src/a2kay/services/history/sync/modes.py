from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from a2kay.services.history.sync.notices import Notice

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    import git_porcelain as git
    from git_porcelain.tree_merge import TreeMerge

    from a2kay.services.git_blobs import Blobs
    from a2kay.services.history.sync.records import MergePlan


type Entry = tuple[str, str] | None


@dataclass(frozen=True)
class _Sides:
    base: Entry
    published: Entry
    late: Entry

    @property
    def special(self) -> bool:
        return any(entry is not None and entry[0] not in {"100644", "100755"} for entry in (self.base, self.published, self.late))

    @property
    def chosen(self) -> Entry:
        if self.special:
            return self.published if self.late in {self.base, self.published} or self.published != self.base else self.late
        old, sent, unsent = (entry[0] if entry else None for entry in (self.base, self.published, self.late))
        mode = sent if unsent in {old, sent} or sent != old else unsent
        content = self.published or self.late or self.base
        return (mode or content[0], content[1]) if content else None

    @property
    def clash(self) -> bool:
        values = (self.base, self.published, self.late)
        compared = values if self.special else tuple(entry[0] if entry else None for entry in values)
        return compared[1] != compared[2] and compared[0] not in {compared[1], compared[2]}

    def notice(self, reader: git.RealRepo, path: str, source: str, blobs: Blobs | None) -> Notice:
        content = (
            None
            if self.late is None
            else (
                self.late[1].encode()
                if self.late[0] == "160000"
                else blobs.read(self.late[1])
                if blobs is not None
                else reader.run(reader.path, "cat-file", "blob", self.late[1]).raw
            )
        )
        return Notice(
            path=path,
            reason="The file's contents or permissions changed on both machines; the published version was kept",
            side="late",
            content=content,
            mode=self.late[0] if self.late is not None else None,
            field="mode",
            source_path=source,
        )


def prepare(
    reader: git.RealRepo,
    merged: TreeMerge,
    plan: MergePlan,
    histories: Sequence[Sequence[git.Commit]],
    blobs: Blobs | None = None,
) -> tuple[TreeMerge, dict[str, bytes | None], list[Notice], set[str]]:
    states = _states(reader, merged)
    resolutions = dict(plan.resolutions)
    entries: dict[str, Entry] = {}
    notices: list[Notice] = []
    decided: set[str] = set()
    for path in set().union(*states[:3], resolutions):
        source = [mapping.get(path, path) for mapping in plan.sources]
        sides = _Sides(*(state.get(origin) for state, origin in zip(states[:3], source, strict=True)))
        if sides.special:
            resolutions.pop(path, None)
            decided.add(path)
        elif resolutions.get(path) is None:
            continue
        if sides.chosen != states[3].get(path):
            entries[path] = sides.chosen
        if sides.clash and _human(histories[1], source[2]):
            notices.append(sides.notice(reader, path, source[2], blobs))
    artifacts = _side_files(merged, states, decided)
    entries.update(dict.fromkeys(artifacts))
    decided.update(artifacts)
    if entries:
        merged = _mode_tree(reader, merged, entries)
    return merged, resolutions, notices, decided


def _states(reader: git.RealRepo, merged: TreeMerge) -> list[Mapping[str, tuple[str, str]]]:
    trees = [reader.tree(revision) for revision in (merged.base, merged.theirs, merged.ours, merged.tree)]
    if any(tree is None for tree in trees):
        msg = "cannot read merge modes"
        raise ValueError(msg)
    return [tree.files for tree in trees if tree is not None]


def _side_files(merged: TreeMerge, states: Sequence[Mapping[str, tuple[str, str]]], decided: set[str]) -> set[str]:
    return {
        artifact
        for path in decided
        for revision in (merged.ours, merged.theirs)
        if (artifact := f"{path}~{revision}") in merged.paths
        and all(artifact not in state for state in states[:3])
        and states[3].get(artifact) is not None
        and states[3][artifact] in {state.get(path) for state in states[:3]}
    }


def _mode_tree(reader: git.RealRepo, merged: TreeMerge, entries: Mapping[str, Entry]) -> TreeMerge:
    with TemporaryDirectory(prefix="a2kay-merge-modes-") as folder:
        env = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
        reader.run(reader.path, "read-tree", merged.tree, env=env)
        updates = "".join(
            f"{entry[0]} {entry[1]}\t{path}\0" if entry else f"0 {'0' * len(merged.ours)}\t{path}\0" for path, entry in entries.items()
        )
        reader.run(reader.path, "update-index", "-z", "--index-info", stdin=updates, env=env)
        return replace(merged, tree=reader.run(reader.path, "write-tree", env=env).out.strip())


def _human(commits: Sequence[git.Commit], path: str) -> bool:
    return any(
        path in commit.paths and not dict(commit.trailers).get("A2kay-Principal", "").startswith(("job:", "sync")) for commit in commits
    )
