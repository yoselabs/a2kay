"""Job discovery + metadata extraction by AST (no import/exec).

``list_jobs`` must work on an untrusted vault so an operator can review what is
there before granting trust. So metadata is read by statically parsing each
``.a2kay/jobs/*.py`` for the ``__a2kay_job__`` literal and a ``run`` def — the
file is never imported and its top-level code never runs. The reading is
``plugin_surface.describe_directory``; what the literal means is ``JobMeta`` here.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from plugin_surface import describe_directory
from pydantic import BaseModel, ConfigDict, Field, field_validator

from a2kay.core.coerce import opt_str

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from plugin_surface import Described

# Recognized keys inside a job's ``resource_limits`` override block (all optional,
# each an int byte/count cap). Unknown keys are ignored (forward-compatible).
_RESOURCE_LIMIT_KEYS = frozenset({"memory_bytes", "file_size_bytes", "nproc"})

#: Wall-clock cap a job runs under when it declares none (or declares one we cannot use).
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
    schedule: str | None = None
    triggers: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()
    #: The ontology kinds the job reads or writes by name (ADR 0037). A job whose kinds
    #: are not all registered is skipped and reported, never started to fail mid-run.
    kinds: tuple[str, ...] = ()
    llm_model: str | None = None
    #: The provider the job's model calls go to (``codex-cli``), in place of the registry's; absent keeps the registry's.
    llm_provider: str | None = None
    timeout_seconds: int = _DEFAULT_TIMEOUT_SECONDS
    # Per-job OS resource-limit override (jobs-on-demand-args). A subset of
    # {memory_bytes, file_size_bytes, nproc}; empty means "use a2kay defaults". `nproc` is
    # headroom: how many processes the job may add to what the user already runs.
    resource_limits: dict[str, int] = Field(default_factory=dict)

    @field_validator("schedule", "llm_model", "llm_provider", mode="before")
    @classmethod
    def _as_optional_text(cls, value: object) -> str | None:
        """`schedule: ""` wrote nothing, same as leaving the key out (`opt_str`)."""
        return opt_str(value)

    @field_validator("triggers", "needs", "kinds", mode="before")
    @classmethod
    def _as_text_sequence(cls, value: object) -> tuple[str, ...]:
        """A bare scalar is a ONE-ITEM sequence here: a job's `triggers: "note.created"`
        is one trigger, and an author writing it without the list syntax means that."""
        if isinstance(value, str):
            return (value,)
        if isinstance(value, (list, tuple)):
            return tuple(str(item) for item in cast("Sequence[object]", value))
        return ()

    @field_validator("timeout_seconds", mode="before")
    @classmethod
    def _as_positive_seconds(cls, value: object) -> int:
        """`bool` is excluded deliberately: it is an `int` subclass, and
        `timeout_seconds: true` is a mistake, not a one-second timeout."""
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            return _DEFAULT_TIMEOUT_SECONDS
        return value

    @field_validator("resource_limits", mode="before")
    @classmethod
    def _as_limits(cls, value: object) -> dict[str, int]:
        """Recognized keys → positive ints. Unknown keys are ignored, which is what
        lets a newer job file declare a limit this version has never heard of."""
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
    fields: dict[str, Any] = field(default_factory=dict)
    #: Shipped in the a2kay package (ADR 0080): runs from there, with no copy in the vault and no trust grant.
    bundled: bool = False


def missing_kinds(meta: JobMeta, registered: Collection[str]) -> tuple[str, ...]:
    """The kinds ``meta`` declares that the vault does not register, in declared order."""
    return tuple(kind for kind in meta.kinds if kind not in registered)


def discover(jobs_dir: Path) -> list[JobRecord]:
    """Enumerate ``jobs_dir/*.py`` and parse each by AST. Missing dir → []."""
    return [_record(d) for d in describe_directory(jobs_dir, declaration="__a2kay_job__")]


def bundled_jobs_dir() -> Path:
    """Where a2kay's own jobs live in the installed package."""
    return Path(str(files("a2kay.bootstrap"))) / "jobs"


def pack_jobs_dirs() -> list[Path]:
    """Where the bundled packs keep their jobs: each ``a2kay/packs/<pack>/jobs`` folder (ADR 0097). Found by path, never imported."""
    packs = Path(str(files("a2kay.packs")))
    return sorted(p for p in packs.glob("*/jobs") if p.is_dir())


def discover_all(vault_jobs_dir: Path) -> list[JobRecord]:
    """The bundled jobs (a2kay's own, then each pack's), then the vault's own; a vault file never shadows a bundled job (ADR 0080).

    A copy of a bundled job left in the vault by an earlier install is ignored: the package's runs.
    """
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

    # The file name is the fallback identity, which only the caller knows.
    meta = JobMeta.model_validate({**raw, "name": str(raw.get("name") or path.stem)})
    return JobRecord(path=path, meta=meta, valid=True, fields=raw)


__all__ = ["JobMeta", "JobRecord", "bundled_jobs_dir", "discover", "discover_all", "missing_kinds", "pack_jobs_dirs"]
