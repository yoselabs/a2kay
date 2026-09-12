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

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

# Recognized keys inside a job's ``resource_limits`` override block (all optional,
# each an int byte/count cap). Unknown keys are ignored (forward-compatible).
_RESOURCE_LIMIT_KEYS = frozenset({"memory_bytes", "file_size_bytes", "nproc"})

#: Wall-clock cap a job runs under when it declares none (or declares one we cannot use).
_DEFAULT_TIMEOUT_SECONDS = 300


@dataclass(frozen=True)
class JobMeta:
    name: str
    schedule: str | None = None
    triggers: tuple[str, ...] = ()
    needs: tuple[str, ...] = ()
    llm_model: str | None = None
    timeout_seconds: int = 300
    writes: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()  # documentation only in v0.1 (no per-job deps)
    # Per-job OS resource-limit override (jobs-on-demand-args). A subset of
    # {memory_bytes, file_size_bytes, nproc}; empty means "use a2kay defaults".
    resource_limits: dict[str, int] = field(default_factory=dict)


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

    name = str(raw.get("name") or path.stem)
    meta = JobMeta(
        name=name,
        schedule=_opt_str(raw.get("schedule")),
        triggers=_str_tuple(raw.get("triggers")),
        needs=_str_tuple(raw.get("needs")),
        llm_model=_opt_str(raw.get("llm_model")),
        timeout_seconds=_positive_int(raw.get("timeout_seconds"), _DEFAULT_TIMEOUT_SECONDS),
        writes=_str_tuple(raw.get("writes")),
        requires=_str_tuple(raw.get("requires")),
        resource_limits=_resource_limits(raw.get("resource_limits")),
    )
    return JobRecord(path=path, meta=meta, valid=True, fields=raw)


def _resource_limits(value: object) -> dict[str, int]:
    """Validate a ``resource_limits`` block: recognized keys → positive ints.

    Read statically (metadata-only discovery, no exec). A malformed value or an
    out-of-range entry is dropped rather than raised, keeping the job listable;
    the spawn falls back to a2kay's defaults for anything not supplied.
    """
    if not isinstance(value, dict):
        return {}
    block = cast("dict[object, object]", value)
    out: dict[str, int] = {}
    for key in _RESOURCE_LIMIT_KEYS:
        raw = block.get(key)
        if isinstance(raw, bool) or not isinstance(raw, int):
            continue
        if raw > 0:
            out[key] = raw
    return out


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


def _positive_int(value: object, default: int) -> int:
    """A recognized positive int, or ``default``. Never raises.

    Same policy as :func:`_resource_limits` — a malformed or out-of-range entry is
    dropped, not raised — because discovery is a whole-directory operation: an
    unparseable value used to escape as a `ValueError` out of `int()` and hide every
    other job from `scheduler.tick` and `jobs_for_event`. `bool` is excluded
    deliberately: it is an `int` subclass, and `timeout_seconds: true` is a mistake,
    not a one-second timeout.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return default
    return value


def _opt_str(value: object) -> str | None:
    return None if value is None else str(value)


def _str_tuple(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, (list, tuple)):
        return tuple(str(v) for v in cast("Sequence[object]", value))
    return ()


__all__ = ["JobMeta", "JobRecord", "discover"]
