"""Migration manifest: the durable, reviewable record of the AI-prep decisions.

A manifest is a directory — ``manifest.yml`` (header) plus one ``entries/<slug>.yml``
per source file. The AI-prep pass writes it once (expensive, non-deterministic); the
deterministic writer consumes it (cheap, idempotent). Storing one file per entry keeps
1000+ entries reviewable and diff-friendly, and lets a human edit a single decision
without touching the rest. See ``docs/design/k-migration-readiness.md`` §3.
"""

from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from atomic_io import atomic_write_text
from lean_wire import is_empty
from pydantic import BaseModel, Field
from ruamel.yaml import YAML

from a2kay.core.slug import slugify

if TYPE_CHECKING:
    from collections.abc import Collection

_yaml = YAML(typ="safe")


def _dump_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Render, then write atomically. The manifest is the migration's own record of
    what it did; a torn write is a half-truth about a run that already happened."""
    buf = io.StringIO()
    _yaml.dump(payload, buf)
    atomic_write_text(path, buf.getvalue())


_yaml.default_flow_style = False
#: Never wrap: a folded line break reads back as one space, so a path holding two spaces
#: would come back naming another file.
_yaml.width = 2**31 - 1

#: Longer than the vault default: a manifest entry is named after a whole source
#: PATH, and 48 characters cuts most of them before the filename.
_STEM_MAX = 60

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_FIELDS = ("source_path", "source_hash", "target_kind", "clean_body", "action")
_VALID_ACTIONS = ("create", "skip")


#: A body link to another entry of the same run, whose id does not exist until the writer
#: creates it. Not wikilink syntax, so the write gate never sees it as a broken link; the
#: writer swaps it for ``[[type/id|name]]`` once every entry exists (k-delta-migration D8).
DEFERRED_LINK = re.compile(r"⟦k:([^|⟧]+)\|([^⟧]*)⟧")


def deferred_link(source_path: str, name: str) -> str:
    return f"⟦k:{source_path}|{name}⟧"


def source_hash(data: bytes) -> str:
    """SHA-256 hex digest of raw source bytes — the change-detection key."""
    return hashlib.sha256(data).hexdigest()


def entry_slug(source_path: str) -> str:
    """A filesystem-safe, collision-resistant slug for an entry file name.

    The source_path is the identity; the slug only names the file. A short hash
    suffix disambiguates two source paths that sanitize to the same stem.
    """
    stem = slugify(source_path, max_length=_STEM_MAX, fallback="")
    suffix = hashlib.sha256(source_path.encode("utf-8")).hexdigest()[:8]
    return f"{stem}-{suffix}" if stem else suffix


class Entry(BaseModel):
    """One source file's migration decision — the model IS the entry file's shape.

    Every optional field keeps its empty value rather than being pruned: a manifest is
    reviewed by a human, and `relations: []` says "this pass looked and found none",
    which `validate` and the reviewer both read differently from a missing key.
    """

    source_path: str
    source_hash: str
    target_kind: str
    id: str | None = None
    frontmatter: dict[str, Any] = Field(default_factory=dict)
    clean_body: str = ""
    relations: list[dict[str, Any]] = Field(default_factory=list)
    action: str = "create"
    #: The ``source_path`` of the entry (or of an entity's ``k_source``) this one is
    #: created under. The writer creates parents first (k-delta-migration D6).
    parent_source: str | None = None
    #: A PDF, relative to the header's ``source_root``, attached on create (D7).
    attachment: str | None = None


class ManifestHeader(BaseModel):
    source_root: str = ""
    ontology_pack: str = ""
    created_at: str | None = None
    counts: dict[str, int] = Field(default_factory=dict)


class Manifest:
    """A manifest directory: ``manifest.yml`` + ``entries/<slug>.yml`` files."""

    def __init__(self, dir_: Path) -> None:
        self.dir = Path(dir_)
        self._entries_dir = self.dir / "entries"

    # --- header ----------------------------------------------------------
    def write_header(self, header: ManifestHeader) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / "manifest.yml"
        _dump_atomic(path, header.model_dump(mode="json"))
        return path

    def read_header(self) -> ManifestHeader | None:
        path = self.dir / "manifest.yml"
        if not path.exists():
            return None
        raw: dict[str, Any] = _yaml.load(path.read_text(encoding="utf-8")) or {}
        return ManifestHeader.model_validate(raw)

    # --- entries ---------------------------------------------------------
    def write_entry(self, entry: Entry) -> Path:
        """Write one entry file, replacing any entry already held for that source.

        ONE entry per source path, by construction: :func:`entry_slug` names the file
        after the source alone. Overwriting is the point — re-running the prep pass over
        a changed source must replace its decision, which is what makes manifest
        generation replayable.

        The cost is that a fan-out (a2kay-37t: one K source that became several
        entities) is not expressible here at all, and cannot be detected here either —
        a second entry for one source is byte-identical in shape to a regenerated one.
        The writer refuses such a source instead, before it writes anything, where the
        vault can be consulted for how many entities actually carry it.
        """
        self._entries_dir.mkdir(parents=True, exist_ok=True)
        path = self._entries_dir / f"{entry_slug(entry.source_path)}.yml"
        _dump_atomic(path, entry.model_dump(mode="json"))
        return path

    def _entry_files(self) -> list[Path]:
        if not self._entries_dir.exists():
            return []
        return sorted(self._entries_dir.glob("*.yml"))

    def read_entries(self) -> list[Entry]:
        return [Entry.model_validate(_yaml.load(p.read_text(encoding="utf-8")) or {}) for p in self._entry_files()]

    def read_raw_entries(self) -> list[dict[str, Any]]:
        """Entries as raw dicts (for validation before construction succeeds)."""
        return [(_yaml.load(p.read_text(encoding="utf-8")) or {}) for p in self._entry_files()]


def validate(manifest_dir: Path, *, known_kinds: set[str], known_sources: Collection[str] = ()) -> list[str]:
    """Return a list of human-readable errors; empty means the manifest is valid.

    ``known_sources`` are the ``k_source`` values entities in the vault already carry:
    a ``parent_source`` may name one of them instead of another entry.
    """
    manifest = Manifest(manifest_dir)
    header = manifest.read_header()
    source_root = Path(header.source_root) if header is not None and header.source_root else None
    raws = manifest.read_raw_entries()
    parents = {str(r.get("source_path")) for r in raws} | set(known_sources)
    errors: list[str] = []
    seen_paths: dict[str, int] = {}
    for raw in raws:
        sp = raw.get("source_path", "<unknown>")
        errors.extend(
            f"entry {sp}: missing required field {field_name!r}" for field_name in _REQUIRED_FIELDS if is_empty(raw.get(field_name))
        )
        kind = raw.get("target_kind")
        if kind is not None and kind not in known_kinds:
            errors.append(f"entry {sp}: unknown target_kind {kind!r} (not in ontology)")
        sh = raw.get("source_hash")
        if isinstance(sh, str) and not _SHA256_RE.match(sh):
            errors.append(f"entry {sp}: malformed source_hash (want 64-char sha256 hex)")
        action = raw.get("action")
        if action is not None and action not in _VALID_ACTIONS:
            errors.append(f"entry {sp}: invalid action {action!r} (want create|skip)")
        parent = raw.get("parent_source")
        if not is_empty(parent) and parent not in parents:
            errors.append(f"entry {sp}: parent_source {parent!r} names no entry and no migrated entity")
        errors.extend(_attachment_errors(sp, raw.get("attachment"), source_root))
        seen_paths[sp] = seen_paths.get(sp, 0) + 1
    for sp, n in seen_paths.items():
        if n > 1:
            errors.append(f"duplicate source_path across {n} entries: {sp}")
    return errors


def _attachment_errors(sp: str, attachment: object, source_root: Path | None) -> list[str]:
    """PDFs only (Alex, 2026-10-01), and present under the header's ``source_root``."""
    if is_empty(attachment):
        return []
    name = str(attachment)
    if not name.lower().endswith(".pdf"):
        return [f"entry {sp}: attachment {name!r} is not a PDF; only PDFs are carried"]
    if source_root is None or not (source_root / name).is_file():
        return [f"entry {sp}: attachment {name!r} is missing under the manifest's source_root"]
    return []


def classify_sources(manifest: Manifest, source_root: Path, *, candidates: list[str]) -> dict[str, str]:
    """Classify each candidate source path as ``unchanged`` | ``changed`` | ``new``.

    ``unchanged``/``changed`` compare the file's current bytes against the manifest
    entry's ``source_hash``; ``new`` means no entry exists for that path.
    """
    by_path = {e.source_path: e for e in manifest.read_entries()}
    report: dict[str, str] = {}
    for rel in candidates:
        entry = by_path.get(rel)
        if entry is None:
            report[rel] = "new"
            continue
        current = source_hash((Path(source_root) / rel).read_bytes())
        report[rel] = "unchanged" if current == entry.source_hash else "changed"
    return report


__all__ = [
    "DEFERRED_LINK",
    "Entry",
    "Manifest",
    "ManifestHeader",
    "classify_sources",
    "deferred_link",
    "entry_slug",
    "source_hash",
    "validate",
]
