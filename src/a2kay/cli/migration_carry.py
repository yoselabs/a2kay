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
import re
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
    #: A folder's entity carrying the folder's readme: its stamp is ``k_readme_blob`` (the
    #: entity names the folder, so ``source_hash`` and ``k_blob`` are not the readme's).
    readme: bool = False


@dataclass(frozen=True)
class Carry:
    """What to write: the merged body, and the stamps naming the K version it holds."""

    source: str
    uri: str
    body: str
    source_hash: str
    blob: str
    changed: bool
    readme: bool = False
    #: K's frontmatter, kept in ``extra.k_frontmatter`` when the entity has none there.
    k_frontmatter: Mapping[str, object] | None = None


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
    #: The version the vault took in is not in the source repo's git (carried from an
    #: uncommitted file, edited again since): K's sections the body lacks were appended.
    appended: list[str] = field(default_factory=list)


def plan(
    scope: SourceScope,
    held: Iterable[Held],
    *,
    baseline: Mapping[str, str],
    read_blob: Callable[[str], bytes | None],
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
        base = read_blob(base_id)
        now_fields, now_body = _split(current.decode("utf-8", errors="replace"))
        if base is None:
            missing = _missing_sections(item.body, translate(now_body).strip("\n"))
            body = f"{item.body.rstrip()}\n\n{missing}\n" if missing else item.body
            out.appended.append(item.source)
            out.carries.append(Carry(item.source, item.uri, body, digest, current_id, changed=bool(missing), readme=item.readme))
            continue
        base_fields, base_body = _split(base.decode("utf-8", errors="replace"))
        if base_fields != now_fields:
            out.fields_changed.append(item.source)
        merged, conflicts = merge(item.body, translate(base_body), translate(now_body))
        if conflicts:
            out.conflicts[item.source] = conflicts
            continue
        changed = merged != _ended(item.body)
        out.carries.append(Carry(item.source, item.uri, merged, digest, current_id, changed=changed, readme=item.readme))
    return out


def fill(scope: SourceScope, held: Iterable[Held], *, translate: Callable[[str], str]) -> list[Carry]:
    """The entities whose body holds under half of the text lines of the K file they were
    made from — a summary July wrote — with that K body appended (k-full-text). Reads,
    never writes."""
    out: list[Carry] = []
    for item in sorted(held, key=lambda h: h.source):
        path = scope.root / item.source
        if not item.source.endswith(".md") or scope.excluded(item.source) or not path.is_file():
            continue
        current = path.read_bytes()
        fields, k_body = _split(current.decode("utf-8", errors="replace"))
        theirs = translate(k_body).strip("\n")
        if _share_held(item.body, theirs) >= HELD:
            continue
        missing = _missing_sections(item.body, theirs)
        if item.body.strip() and not missing:
            continue
        body = f"{item.body.rstrip()}\n\n{missing}\n" if item.body.strip() else f"{theirs}\n"
        aside = fields if isinstance(fields, dict) and fields else None
        digest = hashlib.sha256(current).hexdigest()
        out.append(Carry(item.source, item.uri, body, digest, blob_id(current), changed=True, readme=item.readme, k_frontmatter=aside))
    return out


#: Share of a K file's text lines a body must hold to count as holding the file.
HELD = 0.5


_HEADING_LINE = re.compile(r"^#{1,6} ")


def _missing_sections(body: str, k_body: str) -> str:
    """K's sections (split at headings) that ``body`` does not hold, in K's order: a section
    July kept is not written twice. A heading with no text of its own goes with the next
    section kept."""
    sections: list[list[str]] = [[]]
    for line in k_body.splitlines():
        if _HEADING_LINE.match(line) and sections[-1]:
            sections.append([])
        sections[-1].append(line)
    out: list[str] = []
    pending: list[str] = []
    for section in sections:
        text = "\n".join(section).strip("\n")
        if not _text_lines(text):
            pending.append(text)
            continue
        if _share_held(body, text) < HELD:
            out += [*pending, text]
        pending = []
    return "\n\n".join(out)


def _share_held(body: str, k_body: str) -> float:
    return share_held(_text_lines(body), k_body)


def share_held(have: set[str], k_body: str) -> float:
    """The share of ``k_body``'s text lines found in ``have`` (from :func:`text_lines`),
    compared without markup; 1.0 when K has no text line to hold."""
    lines = _text_lines(k_body)
    if not lines:
        return 1.0
    return sum(1 for line in lines if line in have) / len(lines)


def text_lines(text: str) -> set[str]:
    """The lines of ``text`` :func:`share_held` compares."""
    return _text_lines(text)


_MARKUP = re.compile(r"[`*_>#|\-\s]+")
_LINKED = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_WIKI = re.compile(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]")


#: Shorter lines (headings, labels, "TBD") repeat across files and identify nothing.
_IDENTIFYING = 25


def _text_lines(text: str) -> set[str]:
    """Lines of prose long enough to identify (25+ characters), links reduced to their
    words and markup dropped, so a reformatted line still matches."""
    out = set()
    for raw in text.splitlines():
        line = _MARKUP.sub(" ", _WIKI.sub(r"\1", _LINKED.sub(r"\1", raw))).strip().lower()
        if len(line) >= 25:
            out.add(line)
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


def git_blob_reader(root: Path) -> Callable[[str], bytes | None]:
    """Read a blob of the source repo by id; ``None`` when git does not store it."""

    def read(blob: str) -> bytes | None:
        done = subprocess.run(["git", "-C", str(root), "cat-file", "blob", blob], check=False, capture_output=True)
        return done.stdout if done.returncode == 0 else None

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


__all__ = [
    "HELD",
    "Carry",
    "CarryPlan",
    "Held",
    "fill",
    "git_blob_reader",
    "git_written_finder",
    "merge",
    "plan",
    "share_held",
    "text_lines",
]
