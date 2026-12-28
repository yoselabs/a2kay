from __future__ import annotations

import json
from importlib.resources import files


def _load() -> dict[str, list[str]]:
    raw = (files("a2kay_migrations.ontology") / "shipped_kinds.json").read_text(encoding="utf-8")
    loaded: dict[str, list[str]] = json.loads(raw)
    return {name: list(digests) for name, digests in loaded.items()}


try:
    TABLE: dict[str, list[str]] = _load()
except (OSError, ValueError):
    TABLE = {}


def was_shipped(name: str, digest: str | None) -> bool:
    return digest is not None and digest in TABLE.get(name, [])
