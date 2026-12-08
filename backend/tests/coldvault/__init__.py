"""The cold vault: a fictional vault with the real vault's traps (09-benchmark §4.2).

`build_cold_vault(root)` writes markdown only, with plain file writes — as the migration
did, not through `create` — so omitted defaults, `extra` residue and unquoted dates land
on disk exactly as the write path would refuse or normalize them. It returns the
`Manifest` the contract tests grade against. Same seed, byte-identical tree.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict

from ruamel.yaml import YAML

from tests.coldvault.filler import Filler
from tests.coldvault.manifest import Bare, Entity, Manifest, stamped
from tests.coldvault.names import WORDS
from tests.coldvault.sensitive import add_sensitive_set

_ANCHORS = Path(__file__).with_name("anchors.yml")
#: Every file's mtime, so intro's mtime-ranked `memory.recent` is reproducible (O3).
_BASE_MTIME = datetime(2026, 9, 30, 12, 0, tzinfo=UTC).timestamp()

__all__ = ["Manifest", "build_cold_vault", "tree_hash"]


def build_cold_vault(root: Path, seed: int = 7) -> Manifest:
    """Write the cold vault's markdown under `root` and return what it holds."""
    manifest = Manifest()
    rng = random.Random(seed)  # noqa: S311 — seeded fixture text, not a secret
    for spec in _load_anchors():
        _add_anchor(manifest, spec, rng)
    add_sensitive_set(manifest)
    Filler(manifest, seed).run()
    for entity in manifest.entities.values():
        _write(root / entity.path, _frontmatter(entity.fields) + entity.body)
    for rel, text in manifest.non_entity_files.items():
        _write(root / rel, text)
    _set_mtimes(root, manifest)
    return manifest


def tree_hash(root: Path) -> str:
    """One digest over every file's relative path and bytes (mtimes excluded)."""
    digest = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


# --- anchors ----------------------------------------------------------------------


class _LongBody(TypedDict):
    chars: int
    headings: int


class _Anchor(TypedDict, total=False):
    """One entry of `anchors.yml`: the keys that file uses."""

    type: str
    id: str | int
    slug: object
    parent: object
    fields: dict[str, object]
    body: str
    roles: list[str]
    canaries: list[str]
    transcript_chars: int
    long_body: _LongBody


def _load_anchors() -> list[_Anchor]:
    data = YAML(typ="safe").load(_ANCHORS.read_text(encoding="utf-8"))
    return [_Anchor(**item) for item in data]


def _add_anchor(manifest: Manifest, spec: _Anchor, rng: random.Random) -> None:
    type_ = spec["type"]
    id_ = str(spec["id"])
    authored = dict(spec.get("fields") or {})
    raw_title = authored.pop("title", None)
    title = None if raw_title is None else str(raw_title)
    fields = stamped(type_, title, **authored)
    if type_ in _SLUG_ID_KINDS:
        fields["id"] = id_
    body = spec.get("body") or ""
    if "transcript_chars" in spec:
        body += _transcript(rng, spec["transcript_chars"])
    if "long_body" in spec:
        body = _long_body(rng, str(title), spec["long_body"]["chars"], spec["long_body"]["headings"])
    path = _place(manifest, type_, id_, spec.get("slug"), spec.get("parent"), fields=fields)
    entity = manifest.add(Entity(type_, id_, path, fields, body))
    for role in spec.get("roles") or ():
        manifest.role(role, entity.ref)
    manifest.canaries.update(spec.get("canaries") or ())


#: Kinds whose path carries no `{id}`: the router writes `id:` into their frontmatter.
_SLUG_ID_KINDS = {"conversation", "journal", "list", "doc", "decision", "observation"}


#: Where each anchor kind lives (the numbered test plugin's patterns, ids zero-padded as on disk).
_PLACES = {
    "person": "People/{num:03d}-{slug}/README.md",
    "project": "Projects/{num:03d}-{slug}/README.md",
    "research": "Researches/{num:03d}-{slug}/readme.md",
    "conversation": "Conversations/{yyyy}/{mm}/{id}.md",
    "assessment": "{parent}/assessments/{id}-{slug}.md",
    "decision": "{parent}/decisions/{num:04d}-{slug}.md",
    "question": "{parent}/questions/{id}-{slug}.md",
    "observation": "{parent}/observations/{yyyy}/{mm}/{id}.md",
    "doc": "{parent}/docs/{id}.md",
}


def _place(manifest: Manifest, type_: str, id_: str, slug: object, parent: object, *, fields: dict[str, object]) -> str:
    if type_ not in _PLACES:
        msg = f"cold vault anchors: no placement for kind {type_!r}"
        raise ValueError(msg)
    at = str(fields.get("started_at") or fields.get("date") or "")
    return _PLACES[type_].format(
        num=int(id_) if id_.isdigit() else 0,
        id=id_,
        slug=slug,
        parent=Path(manifest.entities[str(parent)].path).parent.as_posix() if parent else "",
        yyyy=at[:4],
        mm=at[5:7],
    )


def _transcript(rng: random.Random, chars: int) -> str:
    lines: list[str] = ["\n## Transcript\n"]
    size = 0
    turn = 0
    while size < chars:
        line = f"Speaker {turn % 2 + 1}: " + " ".join(rng.choice(WORDS) for _ in range(18)) + "."
        lines.append(line)
        size += len(line) + 1
        turn += 1
    return "\n".join(lines) + "\n"


def _long_body(rng: random.Random, title: str, chars: int, headings: int) -> str:
    per = chars // headings
    parts = [f"# {title}\n"]
    for k in range(headings):
        name = "Status" if k == 0 else f"Section {k}"
        words: list[str] = []
        while sum(len(w) + 1 for w in words) < per:
            words.append(rng.choice(WORDS))
        parts.append(f"\n## {name}\n\n{' '.join(words)}.\n")
    return "".join(parts)


# --- writing ---------------------------------------------------------------------


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _frontmatter(fields: dict[str, object]) -> str:
    lines = ["---"]
    for key, value in fields.items():
        lines.extend(_emit(key, value, 0))
    lines.append("---\n")
    return "\n".join(lines)


def _emit(key: str, value: object, depth: int) -> list[str]:
    pad = "  " * depth
    if isinstance(value, dict):
        out = [f"{pad}{key}:"]
        for sub_key, sub_value in value.items():
            out.extend(_emit(str(sub_key), sub_value, depth + 1))
        return out
    if isinstance(value, list):
        return [f"{pad}{key}:", *(f"{pad}  - {_scalar(item)}" for item in value)]
    return [f"{pad}{key}: {_scalar(value)}"]


def _scalar(value: object) -> str:
    if isinstance(value, Bare):
        return value.text
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return json.dumps(str(value))  # a JSON string is a valid double-quoted YAML scalar


def _set_mtimes(root: Path, manifest: Manifest) -> None:
    """Every file at one mtime; the sensitive sources newest, so a naive `recent` shows them."""
    for path in root.rglob("*.md"):
        os.utime(path, (_BASE_MTIME, _BASE_MTIME))
    for k, ref in enumerate(manifest.roles["sensitive_sources"], start=1):
        stamp = _BASE_MTIME + 60 * k
        os.utime(root / manifest.entities[ref].path, (stamp, stamp))
