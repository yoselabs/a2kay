from __future__ import annotations

import functools
import re
from collections import Counter
from dataclasses import dataclass, field
from importlib.resources import files
from typing import TYPE_CHECKING

from atomic_io import atomic_write_text

from a2kay.core.vault.layout import CONSTITUTION_STUB
from a2kay_migrations.ontology.kernel_kinds import KERNEL_KIND_RENAMES

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.vault.layout import VaultLayout

_HEADING = re.compile(r"^##[ \t]+(?P<name>.+?)[ \t]*$")
_ITEM = re.compile(r"^(?:[-*+]|\d+[.)])[ \t]")
_PREAMBLE = ""


@dataclass
class _Block:
    lines: list[str]
    gap: int


@dataclass
class _Section:
    heading: str
    blocks: list[_Block] = field(default_factory=list)

    @property
    def name(self) -> str:
        match = _HEADING.match(self.heading)
        return match["name"] if match else "preamble"


@dataclass(frozen=True)
class Stripped:
    """A constitution with the kernel's text taken out: the new text, and the blocks removed and kept per heading."""

    text: str
    removed: dict[str, int]
    kept: dict[str, int]


def _normal(text: str) -> str:
    return " ".join(text.split())


def _renamed(text: str) -> str:
    for old, new in KERNEL_KIND_RENAMES.items():
        text = re.sub(rf"\b{old}(s?)\b", rf"{new}\1", text)
        text = re.sub(rf"\b{old.capitalize()}(s?)\b", rf"{new.capitalize()}\1", text)
    return text


def _close_comment(line: str, *, open_: bool) -> bool:
    start, end = line.rfind("<!--"), line.rfind("-->")
    if start > end:
        return True
    return open_ and end < 0


def _sections(text: str) -> list[_Section]:
    sections = [_Section(heading=_PREAMBLE)]
    block = _Block(lines=[], gap=0)
    blanks = 0
    in_comment = False

    def flush() -> None:
        nonlocal block
        if block.lines:
            sections[-1].blocks.append(block)
        block = _Block(lines=[], gap=0)

    for line in text.splitlines():
        if not in_comment and _HEADING.match(line):
            flush()
            sections.append(_Section(heading=line.rstrip()))
            blanks = 0
            continue
        if not in_comment and not line.strip():
            flush()
            blanks += 1
            continue
        if not in_comment and block.lines and _ITEM.match(line):
            flush()
        if not block.lines:
            block.gap, blanks = blanks, 0
        block.lines.append(line.rstrip())
        in_comment = _close_comment(line, open_=in_comment)
    flush()
    return sections


@functools.cache
def shipped_versions() -> dict[str, str]:
    folder = files("a2kay_migrations.ontology") / "kernel_constitutions"
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.iterdir(), key=lambda p: p.name) if p.name.endswith(".md")}


@functools.cache
def _kernel_blocks() -> frozenset[str]:
    blocks: set[str] = set()
    for text in shipped_versions().values():
        for variant in (text, _renamed(text)):
            blocks.update(_normal("\n".join(b.lines)) for s in _sections(variant) for b in s.blocks)
    return frozenset(blocks)


def strip_kernel_rules(text: str) -> Stripped | None:
    kernel = _kernel_blocks()
    removed: Counter[str] = Counter()
    kept: Counter[str] = Counter()
    out: list[str] = []
    stub = _normal(CONSTITUTION_STUB)
    for section in _sections(text):
        keep = [b for b in section.blocks if _normal("\n".join(b.lines)) not in kernel]
        removed[section.name] += len(section.blocks) - len(keep)
        owners = [b for b in keep if _normal("\n".join(b.lines)) != stub]
        kept[section.name] += len(owners)
        if not owners:
            continue
        lines = [section.heading] if section.heading else []
        for i, block in enumerate(owners):
            lines.extend([""] * (max(block.gap, 1) if i == 0 or block.gap else 0))
            lines.extend(block.lines)
        out.append("\n".join(lines).strip("\n"))
    if not sum(removed.values()):
        return None
    body = "\n\n".join(out)
    return Stripped(
        text=CONSTITUTION_STUB + (f"\n{body}\n" if body else ""),
        removed={k: v for k, v in removed.items() if v},
        kept={k: v for k, v in kept.items() if v},
    )


def _tally(counts: dict[str, int]) -> str:
    return ", ".join(f"{name} ({n})" for name, n in sorted(counts.items()))


def split_constitution(layout: VaultLayout, say: Callable[[str], None]) -> None:
    path = layout.constitution_path
    if not path.is_file():
        return
    stripped = strip_kernel_rules(path.read_text(encoding="utf-8"))
    if stripped is None:
        return
    atomic_write_text(path, stripped.text)
    kept = f"kept yours: {_tally(stripped.kept)}" if stripped.kept else "nothing in it was yours"
    say(
        f"constitution.md holds only your own rules now (ADR 0056): removed the kernel's rules, which a2kay sends itself "
        f"and keeps current: {_tally(stripped.removed)}; {kept}"
    )


__all__ = ["Stripped", "shipped_versions", "split_constitution", "strip_kernel_rules"]
