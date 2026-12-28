from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, cast

from atomic_io import atomic_write_text
from verb_cli import spec_from_json, spec_to_json

from a2kay.transport.version import build_identity

if TYPE_CHECKING:
    import argparse
    from collections.abc import Mapping

    from verb_cli import FlagSpec

_FORMAT = 6


def add_global_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--vault", type=Path, default=None, help="the vault to use (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--config", type=Path, default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument(
        "--json", dest="as_json", action="store_true", help="print row lists as JSON objects (the default is TSV, as an agent's MCP reply)"
    )


def table_path(identity: str | None = None) -> Path:
    key = hashlib.sha256((identity or _key()).encode()).hexdigest()[:16]
    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return root / "a2kay" / f"cli-verbs-{key}.json"


def write(dispatch: Mapping[tuple[str, str], list[FlagSpec]], aliases: Mapping[str, tuple[str, str]] | None = None) -> bool:
    path = table_path()
    if path.exists():
        return True
    verbs: dict[str, list[dict[str, object]]] = {}
    for (slug, leaf), specs in dispatch.items():
        verbs[f"{slug} {leaf}"] = [spec_to_json(spec) for spec in specs]
    try:
        text = json.dumps(
            {"format": _FORMAT, "verbs": verbs, "aliases": {k: list(v) for k, v in (aliases or {}).items()}}, ensure_ascii=False
        )
    except TypeError:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, text)
    return True


def alias_of(name: str) -> tuple[str, str] | None:
    try:
        table = cast("dict[str, object]", json.loads(table_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
    aliases = cast("dict[str, list[str]]", table.get("aliases", {}))
    pair = aliases.get(name) if table.get("format") == _FORMAT else None
    return (pair[0], pair[1]) if pair else None


def specs_for(slug: str, leaf: str) -> list[FlagSpec] | None:
    try:
        table = cast("dict[str, object]", json.loads(table_path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
    if table.get("format") != _FORMAT:
        return None
    rows = cast("dict[str, list[dict[str, object]]]", table.get("verbs", {})).get(f"{slug} {leaf}")
    return None if rows is None else [spec_from_json(row) for row in rows]


def wire_args(kwargs: dict[str, object], specs: list[FlagSpec]) -> dict[str, object]:
    wire = {spec.dest: spec.flag.removeprefix("--").replace("-", "_") for spec in specs}
    return {wire[k]: _json_value(v) for k, v in kwargs.items()}


def _json_value(value: object) -> object:
    dump = getattr(value, "model_dump", None)
    if dump is not None:
        return dump(mode="json", by_alias=True)
    return str(value) if isinstance(value, Path) else value


def _key() -> str:
    identity = build_identity()
    if "+" in identity:
        return identity
    routers = Path(__file__).resolve().parents[1] / "routers"
    stamp = max((p.stat().st_mtime_ns for p in routers.glob("*.py")), default=0)
    return f"{identity}@{stamp}"


__all__ = ["add_global_options", "specs_for", "table_path", "wire_args", "write"]
