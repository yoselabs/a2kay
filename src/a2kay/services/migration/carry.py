"""K edits made since the vault took a file in, merged into the entity made from it (carry-k-edits).

July wrote an entity per K file and then edited its body by hand: links turned into vault
links, a ``Related:`` line, references reworded. K kept changing too. Replacing the body
with K's current text undoes July's work, so the change is three-way merged instead — base:
the version the vault last took in, theirs: K now, ours: the vault body (D1). Both K
versions go through the same link rewrite first, so a line K left alone is equal in both and
the vault's line wins (D2). A conflict writes nothing.
"""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.core import frontmatter_io
from a2kay.services.migration.delta import blob_id

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from a2kay.services.migration.source_scope import SourceScope


@dataclass(frozen=True)
class Held:
    """One entity the vault made from one K file."""

    source: str
    uri: str
    body: str
    extra: Mapping[str, object]
    #: The entity names this file, so its stamps can say which version it holds. ``False``
    #: for a folder's entity carrying the folder's readme: the merge base stays the baseline.
    stamp: bool = True


@dataclass(frozen=True)
class Carry:
    """What to write: the merged body, and the stamps naming the K version it holds."""

    source: str
    uri: str
    body: str
    source_hash: str
    blob: str
    changed: bool
    stamp: bool = True


@dataclass
class CarryPlan:
    carries: list[Carry] = field(default_factory=list)
    #: source -> conflicting hunks.
    conflicts: dict[str, int] = field(default_factory=dict)
    #: K's frontmatter changed: listed for a person, not merged (D4).
    fields_changed: list[str] = field(default_factory=list)
    #: K changed it, and the vault keeps no version to merge from: written by the writer
    #: after the baseline — re-prep it instead.
    no_base: list[str] = field(default_factory=list)


def plan(
    scope: SourceScope,
    held: Iterable[Held],
    *,
    baseline: Mapping[str, str],
    read_blob: Callable[[str], bytes],
    translate: Callable[[str], str],
    written: Callable[[str, str], str | None] = lambda _source, _digest: None,
) -> CarryPlan:
    """What carrying each held file's K edits would write. Reads, never writes.

    The merge base is the version the vault last took in (D3): the blob a carry stamped;
    else the version whose sha256 the writer stamped, found by ``written``; else the
    baseline commit's."""
    out = CarryPlan()
    for item in sorted(held, key=lambda h: h.source):
        path = scope.root / item.source
        if not item.source.endswith(".md") or scope.excluded(item.source) or not path.is_file():
            continue
        current = path.read_bytes()
        digest = hashlib.sha256(current).hexdigest()
        if item.extra.get("source_hash") == digest:
            continue
        stamped = item.extra.get("source_hash")
        took = written(item.source, str(stamped)) if stamped and not item.extra.get("k_blob") else None
        base_id = str(item.extra.get("k_blob") or took or baseline.get(item.source) or "")
        current_id = blob_id(current)
        if base_id == current_id:
            continue
        if not base_id:
            out.no_base.append(item.source)
            continue
        base_fields, base_body = _split(read_blob(base_id).decode("utf-8", errors="replace"))
        now_fields, now_body = _split(current.decode("utf-8", errors="replace"))
        if base_fields != now_fields:
            out.fields_changed.append(item.source)
        merged, conflicts = merge(item.body, translate(base_body), translate(now_body))
        if conflicts:
            out.conflicts[item.source] = conflicts
            continue
        changed = merged != _ended(item.body)
        if changed or item.stamp:
            out.carries.append(Carry(item.source, item.uri, merged, digest, current_id, changed=changed, stamp=item.stamp))
    return out


def _split(text: str) -> tuple[object, str]:
    """``(frontmatter, body)``; a block that does not parse compares as its text."""
    try:
        doc = frontmatter_io.parse(text)
    except frontmatter_io.FrontmatterError:
        if text.startswith("---\n") and "\n---\n" in text[4:]:
            head, body = text[4:].split("\n---\n", 1)
            return head, body
        return None, text
    return dict(doc.frontmatter), doc.body


def _ended(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


#: Longer than any run of ``=`` or ``<`` a markdown body holds (a setext underline).
_MARK = 15


def merge(ours: str, base: str, theirs: str) -> tuple[str, int]:
    """``git merge-file``: the merged text and how many hunks still conflict.

    git calls two changes that touch a conflict even when one side only added lines — July's
    ``Related:`` line in place of a heading, K's later banner above that heading. Such a
    hunk is resolved (:func:`_beside`); two rewrites of the same lines stay a conflict.
    """
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            p = Path(tmp) / name
            p.write_text(_ended(text), encoding="utf-8")
            paths.append(str(p))
        done = subprocess.run(["git", "merge-file", "-p", "--diff3", f"--marker-size={_MARK}", *paths], capture_output=True, check=False)
    if done.returncode < 0 or done.returncode > 127:  # git's own error range
        msg = f"git merge-file failed: {done.stderr.decode(errors='replace')}"
        raise RuntimeError(msg)
    return _insertions_kept(done.stdout.decode("utf-8"))


def _insertions_kept(text: str) -> tuple[str, int]:
    out: list[str] = []
    left = 0
    lines = text.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        if not lines[i].startswith("<" * _MARK):
            out.append(lines[i])
            i += 1
            continue
        hunk: dict[str, list[str]] = {"ours": [], "base": [], "theirs": []}
        side, start = "ours", i
        i += 1
        while not lines[i].startswith(">" * _MARK):
            if lines[i].startswith("|" * _MARK):
                side = "base"
            elif lines[i].rstrip("\n") == "=" * _MARK:
                side = "theirs"
            else:
                hunk[side].append(lines[i])
            i += 1
        i += 1
        resolved = _beside(*("".join(hunk[k]) for k in ("ours", "base", "theirs")))
        if resolved is None:
            out.extend(lines[start:i])
            left += 1
        else:
            out.append(resolved)
    return "".join(out), left


def _beside(ours: str, base: str, theirs: str) -> str | None:
    """A hunk one side only added to — beside the base left as it was — keeps both sides'
    work: the other side's version of the base, with that addition where it was made.
    Both sides adding with no base between them: the vault's text first. An addition the
    other side already holds is not added again — a readme carried into its folder's entity
    keeps the baseline as its base, so a re-run meets its own earlier carry."""
    if not base.strip():
        return ours if theirs.strip() in ours else ours + theirs
    for added, rewrote in ((theirs, ours), (ours, theirs)):
        if added.endswith(base):
            addition = added[: len(added) - len(base)]
            return rewrote if addition.strip() in rewrote else addition + rewrote
        if added.startswith(base):
            addition = added[len(base) :]
            return rewrote if addition.strip() in rewrote else rewrote + addition
    return None


def git_blob_reader(root: Path) -> Callable[[str], bytes]:
    """Read a blob of the source repo by id."""

    def read(blob: str) -> bytes:
        return subprocess.run(["git", "-C", str(root), "cat-file", "blob", blob], check=True, capture_output=True).stdout

    return read


def git_written_finder(root: Path) -> Callable[[str, str], str | None]:
    """The blob id of the version of a file in the source repo's history whose sha256 is
    the one given: the version the writer took in."""

    def find(rel: str, digest: str) -> str | None:
        git = ["git", "-C", str(root)]
        commits = subprocess.run([*git, "log", "--format=%H", "--", rel], check=True, capture_output=True, text=True).stdout.split()
        for commit in commits:
            data = subprocess.run([*git, "show", f"{commit}:{rel}"], capture_output=True, check=False).stdout
            if hashlib.sha256(data).hexdigest() == digest:
                return blob_id(data)
        return None

    return find


__all__ = ["Carry", "CarryPlan", "Held", "git_blob_reader", "git_written_finder", "merge", "plan"]
