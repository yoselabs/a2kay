"""Job discovery + metadata extraction by AST (no import/exec).

``list_jobs`` must work on an untrusted vault so an operator can review what is
there before granting trust. So metadata is read by statically parsing each
``.a2kay/jobs/*.py`` for the ``__a2kay_job__`` literal and a ``run`` def — the
file is never imported and its top-level code never runs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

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
    llm_model: str | None = None
    timeout_seconds: int = _DEFAULT_TIMEOUT_SECONDS
    writes: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()  # documentation only in v0.1 (no per-job deps)
    # Per-job OS resource-limit override (jobs-on-demand-args). A subset of
    # {memory_bytes, file_size_bytes, nproc}; empty means "use a2kay defaults".
    resource_limits: dict[str, int] = Field(default_factory=dict)

    @field_validator("schedule", "llm_model", mode="before")
    @classmethod
    def _as_optional_text(cls, value: object) -> str | None:
        return None if value is None else str(value)

    @field_validator("triggers", "needs", "writes", "requires", mode="before")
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


def discover(jobs_dir: Path) -> list[JobRecord]:
    """Enumerate ``jobs_dir/*.py`` and parse each by AST. Missing dir → []."""
    if not jobs_dir.exists():
        return []
    return [_parse_job(path) for path in sorted(jobs_dir.glob("*.py"))]


def _parse_job(path: Path) -> JobRecord:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError) as exc:
        return JobRecord(path=path, meta=None, valid=False, reason=f"unparseable: {exc}")

    raw = _find_metadata_literal(tree)
    if raw is None:
        return JobRecord(path=path, meta=None, valid=False, reason="missing __a2kay_job__ dict literal")
    if not _has_run_def(tree):
        return JobRecord(path=path, meta=None, valid=False, reason="missing run(ctx) entrypoint")

    # The file name is the fallback identity, which only the caller knows.
    meta = JobMeta.model_validate({**raw, "name": str(raw.get("name") or path.stem)})
    return JobRecord(path=path, meta=meta, valid=True, fields=raw)


def _find_metadata_literal(tree: ast.Module) -> dict[str, Any] | None:
    """Return the literal value of a top-level ``__a2kay_job__ = {...}``.

    Both the bare `__a2kay_job__ = {...}` and the annotated
    `__a2kay_job__: dict[str, Any] = {...}` are accepted — the latter is an
    `ast.AnnAssign`, and reading only `ast.Assign` made an annotation silently
    un-discover the job.

    Only a pure literal is accepted (``ast.literal_eval``); a computed value
    makes the job invalid rather than triggering evaluation.
    """
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name) and target.id == "__a2kay_job__":
                try:
                    literal = ast.literal_eval(value)
                except (ValueError, SyntaxError):
                    return None
                return literal if isinstance(literal, dict) else None
    return None


def _has_run_def(tree: ast.Module) -> bool:
    return any(isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == "run" for node in tree.body)


__all__ = ["JobMeta", "JobRecord", "discover"]
