from __future__ import annotations

from dataclasses import dataclass, field, replace
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, cast

from plugin_surface import describe_directory
from pydantic import BaseModel, ConfigDict, Field, field_validator

from a2kay.core.schema.coerce import opt_str

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from plugin_surface import Described

_RESOURCE_LIMIT_KEYS = frozenset({"memory_bytes", "file_size_bytes", "nproc"})

_DEFAULT_TIMEOUT_SECONDS = 300


class JobMeta(BaseModel):
    """A job's declared metadata — and the reader for it, which is TOTAL.

    Every validator below drops a value it cannot use and falls back to the default.
    That is not politeness: discovery is a whole-directory operation, so a value that
    raises hides every OTHER job in the directory from `scheduler.tick` and
    `jobs_for_event`. One job file with `timeout_seconds: "5m"` did exactly that
    (`567297a`) — an unparseable value escaping as a `ValueError` out of `int()`.

    The policy lives on the model rather than at the one call site that parses a file,
    so a second reader of untrusted job metadata cannot forget it.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    name: str
    claim: bool = True
    schedule: str | None = None
    triggers: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()
    llm_model: str | None = None
    llm_provider: str | None = None
    timeout_seconds: int = _DEFAULT_TIMEOUT_SECONDS
    resource_limits: dict[str, int] = Field(default_factory=dict)

    @field_validator("claim", mode="before")
    @classmethod
    def _as_claim(cls, value: object) -> bool:
        return value if isinstance(value, bool) else True

    @field_validator("schedule", "llm_model", "llm_provider", mode="before")
    @classmethod
    def _as_optional_text(cls, value: object) -> str | None:
        return opt_str(value)

    @field_validator("triggers", "needs", "kinds", mode="before")
    @classmethod
    def _as_text_sequence(cls, value: object) -> tuple[str, ...]:
        if isinstance(value, str):
            return (value,)
        if isinstance(value, (list, tuple)):
            return tuple(str(item) for item in cast("Sequence[object]", value))
        return ()

    @field_validator("timeout_seconds", mode="before")
    @classmethod
    def _as_positive_seconds(cls, value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            return _DEFAULT_TIMEOUT_SECONDS
        return value

    @field_validator("resource_limits", mode="before")
    @classmethod
    def _as_limits(cls, value: object) -> dict[str, int]:
        if not isinstance(value, dict):
            return {}
        block = cast("dict[object, object]", value)
        return {
            key: raw for key in _RESOURCE_LIMIT_KEYS if isinstance(raw := block.get(key), int) and not isinstance(raw, bool) and raw > 0
        }


@dataclass(frozen=True)
class JobRecord:
    """A discovered job file: its path, parsed metadata, and validity."""

    path: Path
    meta: JobMeta | None
    valid: bool
    reason: str | None = None
    fields: dict[str, object] = field(default_factory=dict)
    bundled: bool = False


def missing_kinds(meta: JobMeta, registered: Collection[str]) -> tuple[str, ...]:
    return tuple(kind for kind in meta.kinds if kind not in registered)


def discover(jobs_dir: Path) -> list[JobRecord]:
    return [_record(d) for d in describe_directory(jobs_dir, declaration="__a2kay_job__")]


def bundled_jobs_dir() -> Path:
    return Path(str(files("a2kay.bundled_jobs")))


def pack_jobs_dirs() -> list[Path]:
    packs = Path(str(files("a2kay.packs")))
    return sorted(p for p in packs.glob("*/jobs") if p.is_dir())


def discover_all(vault_jobs_dir: Path) -> list[JobRecord]:
    folders = (bundled_jobs_dir(), *pack_jobs_dirs())
    bundled = [replace(r, bundled=True) for folder in folders for r in discover(folder) if not r.path.name.startswith("_")]
    taken = {r.path.stem for r in bundled} | {r.meta.name for r in bundled if r.meta is not None}
    own = [r for r in discover(vault_jobs_dir) if r.path.stem not in taken and (r.meta is None or r.meta.name not in taken)]
    return [*bundled, *own]


def _record(described: Described) -> JobRecord:
    path, raw = described.path, described.declaration
    if described.problem in ("unreadable", "unparsable"):
        return JobRecord(path=path, meta=None, valid=False, reason=f"unparseable: {described.detail}")
    if raw is None:
        return JobRecord(path=path, meta=None, valid=False, reason="missing __a2kay_job__ dict literal")
    if "run" not in described.functions:
        return JobRecord(path=path, meta=None, valid=False, reason="missing run(ctx) entrypoint")

    meta = JobMeta.model_validate({**raw, "name": str(raw.get("name") or path.stem)})
    return JobRecord(path=path, meta=meta, valid=True, fields=raw)


__all__ = ["JobMeta", "JobRecord", "bundled_jobs_dir", "discover", "discover_all", "missing_kinds", "pack_jobs_dirs"]
