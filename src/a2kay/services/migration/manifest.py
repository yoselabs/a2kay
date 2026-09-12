"""Migration manifest: the durable, reviewable record of the AI-prep decisions.

A manifest is a directory — ``manifest.yml`` (header) plus one ``entries/<slug>.yml``
per source file. The AI-prep pass writes it once (expensive, non-deterministic); the
deterministic writer consumes it (cheap, idempotent). Storing one file per entry keeps
1000+ entries reviewable and diff-friendly, and lets a human edit a single decision
without touching the rest. See ``docs/design/k-migration-readiness.md`` §3.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

_yaml = YAML(typ="safe")
_yaml.default_flow_style = False

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_FIELDS = ("source_path", "source_hash", "target_kind", "clean_body", "action")
_VALID_ACTIONS = ("create", "skip")


def source_hash(data: bytes) -> str:
    """SHA-256 hex digest of raw source bytes — the change-detection key."""
    return hashlib.sha256(data).hexdigest()


def entry_slug(source_path: str) -> str:
    """A filesystem-safe, collision-resistant slug for an entry file name.

    The source_path is the identity; the slug only names the file. A short hash
    suffix disambiguates two source paths that sanitize to the same stem.
    """
    stem = re.sub(r"[^A-Za-z0-9]+", "-", source_path).strip("-").lower()[:60]
    suffix = hashlib.sha256(source_path.encode("utf-8")).hexdigest()[:8]
    return f"{stem}-{suffix}" if stem else suffix


@dataclass
class Entry:
    source_path: str
    source_hash: str
    target_kind: str
    id: str | None
    frontmatter: dict[str, Any]
    clean_body: str
    relations: list[dict[str, Any]]
    action: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_path": self.source_path,
            "source_hash": self.source_hash,
            "target_kind": self.target_kind,
            "id": self.id,
            "frontmatter": self.frontmatter,
            "clean_body": self.clean_body,
            "relations": self.relations,
            "action": self.action,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Entry:
        return cls(
            source_path=raw["source_path"],
            source_hash=raw["source_hash"],
            target_kind=raw["target_kind"],
            id=raw.get("id"),
            frontmatter=raw.get("frontmatter") or {},
            clean_body=raw.get("clean_body") or "",
            relations=raw.get("relations") or [],
            action=raw.get("action", "create"),
        )


@dataclass
class ManifestHeader:
    source_root: str
    ontology_pack: str
    created_at: str | None = None
    counts: dict[str, int] = field(default_factory=dict)


class Manifest:
    """A manifest directory: ``manifest.yml`` + ``entries/<slug>.yml`` files."""

    def __init__(self, dir_: Path) -> None:
        self.dir = Path(dir_)
        self._entries_dir = self.dir / "entries"

    # --- header ----------------------------------------------------------
    def write_header(self, header: ManifestHeader) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / "manifest.yml"
        with path.open("w", encoding="utf-8") as fh:
            _yaml.dump(
                {
                    "source_root": header.source_root,
                    "ontology_pack": header.ontology_pack,
                    "created_at": header.created_at,
                    "counts": header.counts,
                },
                fh,
            )
        return path

    def read_header(self) -> ManifestHeader | None:
        path = self.dir / "manifest.yml"
        if not path.exists():
            return None
        raw: dict[str, Any] = _yaml.load(path.read_text(encoding="utf-8")) or {}
        return ManifestHeader(
            source_root=raw.get("source_root", ""),
            ontology_pack=raw.get("ontology_pack", ""),
            created_at=raw.get("created_at"),
            counts=raw.get("counts") or {},
        )

    # --- entries ---------------------------------------------------------
    def write_entry(self, entry: Entry) -> Path:
        self._entries_dir.mkdir(parents=True, exist_ok=True)
        path = self._entries_dir / f"{entry_slug(entry.source_path)}.yml"
        with path.open("w", encoding="utf-8") as fh:
            _yaml.dump(entry.to_dict(), fh)
        return path

    def _entry_files(self) -> list[Path]:
        if not self._entries_dir.exists():
            return []
        return sorted(self._entries_dir.glob("*.yml"))

    def read_entries(self) -> list[Entry]:
        return [Entry.from_dict(_yaml.load(p.read_text(encoding="utf-8")) or {}) for p in self._entry_files()]

    def read_raw_entries(self) -> list[dict[str, Any]]:
        """Entries as raw dicts (for validation before construction succeeds)."""
        return [(_yaml.load(p.read_text(encoding="utf-8")) or {}) for p in self._entry_files()]


def validate(manifest_dir: Path, *, known_kinds: set[str]) -> list[str]:
    """Return a list of human-readable errors; empty means the manifest is valid."""
    manifest = Manifest(manifest_dir)
    errors: list[str] = []
    seen_paths: dict[str, int] = {}
    for raw in manifest.read_raw_entries():
        sp = raw.get("source_path", "<unknown>")
        errors.extend(
            f"entry {sp}: missing required field {field_name!r}" for field_name in _REQUIRED_FIELDS if raw.get(field_name) in (None, "")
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
        seen_paths[sp] = seen_paths.get(sp, 0) + 1
    for sp, n in seen_paths.items():
        if n > 1:
            errors.append(f"duplicate source_path across {n} entries: {sp}")
    return errors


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
    "Entry",
    "Manifest",
    "ManifestHeader",
    "classify_sources",
    "entry_slug",
    "source_hash",
    "validate",
]
