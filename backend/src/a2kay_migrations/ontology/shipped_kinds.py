"""The digest of every version of each shipped kind file a2kay ever committed (ADR 0088).

``shipped_kinds.json`` is data generated from git history by ``tools/shipped_kind_history/shipped_kind_history.py``: per kind file name, the
``kind_digest`` (parsed YAML, so comments, key order and flow style do not count) of each version, oldest first, the
current one last. A vault copy whose digest is in the list is an unedited stale shipped file, whatever its ledger says.
"""

from __future__ import annotations

import json
from importlib.resources import files


def _load() -> dict[str, list[str]]:
    raw = (files("a2kay_migrations.ontology") / "shipped_kinds.json").read_text(encoding="utf-8")
    loaded: dict[str, list[str]] = json.loads(raw)
    return {name: list(digests) for name, digests in loaded.items()}


try:
    TABLE: dict[str, list[str]] = _load()
except (OSError, ValueError):  # the generator imports this before the table exists
    TABLE = {}


def was_shipped(name: str, digest: str | None) -> bool:
    """Whether ``digest`` is one version of kind file ``name`` a2kay has shipped."""
    return digest is not None and digest in TABLE.get(name, [])
