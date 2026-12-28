from __future__ import annotations

from typing import TYPE_CHECKING, Final

from atomic_io import atomic_write_text
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from a2kay.core.typed_errors import VaultFormatError

if TYPE_CHECKING:
    from pathlib import Path

VAULT_FORMAT: Final = 15

PREDATES_PROVENANCE: Final = "predates provenance fields (format 7)"

FORMAT_FILE: Final = "vault-format.yml"


def format_path(vault_root: Path) -> Path:
    return vault_root / ".a2kay" / FORMAT_FILE


def read_format(vault_root: Path) -> int | None:
    try:
        return parse_format(format_path(vault_root).read_text(encoding="utf-8"))
    except OSError:
        return None


def parse_format(text: str) -> int | None:
    try:
        raw = YAML(typ="safe").load(text)
    except YAMLError:
        return None
    value = raw.get("format") if isinstance(raw, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def write_format(vault_root: Path, value: int = VAULT_FORMAT) -> None:
    path = format_path(vault_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, f"format: {value}\n")


def format_problem(recorded: int | None) -> str | None:
    if recorded == VAULT_FORMAT:
        return None
    if recorded is None:
        return f"this vault records no format (made by an older a2kay); this a2kay reads format {VAULT_FORMAT} - run `a2kay migrate`"
    if recorded > VAULT_FORMAT:
        return (
            f"this vault is in format {recorded}, written by a newer a2kay; this a2kay reads up to {VAULT_FORMAT} - "
            "update a2kay and restart"
        )
    return f"this vault is in format {recorded}; this a2kay reads format {VAULT_FORMAT} - run `a2kay migrate`"


def require_format(vault_root: Path) -> None:
    recorded = read_format(vault_root)
    if (problem := format_problem(recorded)) is not None:
        raise VaultFormatError(problem, details={"vault": str(vault_root), "vault_format": recorded, "code_format": VAULT_FORMAT})


__all__ = ["FORMAT_FILE", "VAULT_FORMAT", "format_path", "format_problem", "parse_format", "read_format", "require_format", "write_format"]
