"""The CLI's verb table: every router verb's flags, written once per build and read back by
the fast path beside a running server (cli-fast-path D3).

The routers stay the one source: :func:`write` takes the table the full parser was just built
from (`verbs._build_parser`), and the fast path rebuilds one verb's parser from it without
importing a router. The file is keyed by the build identity, so code that changed never reads
a table another build wrote. A flag's type is kept as the converter argparse applies (`int`,
`float`, `path`, `bool`, `str`) or `json`: a JSON flag reaches the server as JSON and the
server validates it, as it does any caller's.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from atomic_io import atomic_write_text
from verb_cli import FlagSpec

from a2kay.cli.flags import takes_words
from a2kay.transport.version import build_identity

if TYPE_CHECKING:
    import argparse
    from collections.abc import Mapping

_BASES: dict[str, Any] = {"int": int, "float": float, "path": Path, "bool": bool, "str": str, "json": object}
_NAMES = {v: k for k, v in _BASES.items() if k != "json"}
_FORMAT = 3


def add_global_options(parser: argparse.ArgumentParser) -> None:
    """The options every verb takes; they go before ``<router> <verb>``."""
    parser.add_argument("--vault", type=Path, default=None, help="the vault to use (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--config", type=Path, default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument(
        "--json", dest="as_json", action="store_true", help="print row lists as JSON objects (the default is TSV, as an agent's MCP reply)"
    )


def table_path(identity: str | None = None) -> Path:
    """Where this build's table lives: the user's cache folder, one file per build identity."""
    key = hashlib.sha256((identity or _key()).encode()).hexdigest()[:16]
    root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return root / "a2kay" / f"cli-verbs-{key}.json"


def write(dispatch: Mapping[tuple[str, str], list[FlagSpec]], aliases: Mapping[str, tuple[str, str]] | None = None) -> bool:
    """Write the table for this build unless it is there already; ``False`` when a flag's
    default is not JSON (the fast path then stays off for this build)."""
    path = table_path()
    if path.exists():
        return True
    verbs: dict[str, list[dict[str, Any]]] = {}
    for (slug, leaf), specs in dispatch.items():
        verbs[f"{slug} {leaf}"] = [_spec_row(spec) for spec in specs]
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
    """The ``(router, verb)`` an MCP verb name stands for, from this build's table."""
    try:
        table: dict[str, Any] = json.loads(table_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pair = table.get("aliases", {}).get(name) if table.get("format") == _FORMAT else None
    return (pair[0], pair[1]) if pair else None


def specs_for(slug: str, leaf: str) -> list[FlagSpec] | None:
    """One verb's flags from this build's table; ``None`` when there is no table or no such verb."""
    try:
        table: dict[str, Any] = json.loads(table_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if table.get("format") != _FORMAT:
        return None
    rows: list[dict[str, Any]] | None = table.get("verbs", {}).get(f"{slug} {leaf}")
    if rows is None:
        return None
    return [
        FlagSpec(
            dest=row["dest"],
            flag=row["flag"],
            base=list[str] if row.get("words") else _BASES[row["base"]],
            needs_json=_is_json(row),
            required=row["required"],
            default=row["default"],
            help=row["help"],
        )
        for row in rows
    ]


def _is_json(row: dict[str, Any]) -> bool:
    base: str = row["base"]
    return base == "json"


def wire_args(kwargs: dict[str, Any], specs: list[FlagSpec]) -> dict[str, Any]:
    """Verb kwargs as the CLI endpoint's tool takes them: by wire name, as JSON data.

    The wire name is the one the flag was made from (the `Field` alias, `type` for `type_`):
    no a2kay alias carries a `-`, so the flag reads back to it.
    """
    wire = {spec.dest: spec.flag.removeprefix("--").replace("-", "_") for spec in specs}
    return {wire[k]: _json_value(v) for k, v in kwargs.items()}


def _json_value(value: Any) -> Any:
    dump = getattr(value, "model_dump", None)
    if dump is not None:
        return dump(mode="json", by_alias=True)
    return str(value) if isinstance(value, Path) else value


def _spec_row(spec: FlagSpec) -> dict[str, Any]:
    base = "json" if spec.needs_json else _NAMES.get(spec.base, "str")
    return {
        "dest": spec.dest,
        "flag": spec.flag,
        "base": base,
        "words": takes_words(spec),
        "required": spec.required,
        "default": spec.default,
        "help": spec.help,
    }


def _key() -> str:
    """The build identity; a git-less install (a bare version) adds the routers' file times."""
    identity = build_identity()
    if "+" in identity:
        return identity
    routers = Path(__file__).resolve().parents[1] / "routers"
    stamp = max((p.stat().st_mtime_ns for p in routers.glob("*.py")), default=0)
    return f"{identity}@{stamp}"


__all__ = ["add_global_options", "specs_for", "table_path", "wire_args", "write"]
