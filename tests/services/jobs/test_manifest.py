"""AST job discovery never executes job code (a2kay-jobs / job-runtime)."""

from __future__ import annotations

from pathlib import Path

from a2kay.services.jobs.manifest import discover


def _write(jobs_dir: Path, name: str, body: str) -> Path:
    jobs_dir.mkdir(parents=True, exist_ok=True)
    p = jobs_dir / name
    p.write_text(body, encoding="utf-8")
    return p


def test_discover_empty_dir(tmp_path: Path) -> None:
    assert discover(tmp_path / "nope") == []


def test_metadata_read_without_execution(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    # A side effect at import time would write this sentinel file.
    sentinel = tmp_path / "EXECUTED"
    _write(
        jobs,
        "summary.py",
        f"from pathlib import Path\n"
        f"Path({str(sentinel)!r}).write_text('ran')\n"
        "__a2kay_job__ = {\n"
        "    'name': 'weekly-summary', 'schedule': 'cron:0 9 * * 1',\n"
        "    'needs': ['llm'], 'llm_model': 'claude-sonnet-4-6', 'timeout_seconds': 120,\n"
        "}\n"
        "def run(ctx):\n    return {}\n",
    )
    records = discover(jobs)
    assert len(records) == 1
    rec = records[0]
    assert rec.valid is True
    assert rec.meta is not None
    assert rec.meta.name == "weekly-summary"
    assert rec.meta.needs == ("llm",)
    assert rec.meta.timeout_seconds == 120
    # Crucially: the side effect did NOT run.
    assert not sentinel.exists()


def test_missing_metadata_is_invalid(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    _write(jobs, "nometa.py", "def run(ctx):\n    return 1\n")
    rec = discover(jobs)[0]
    assert rec.valid is False
    assert "__a2kay_job__" in (rec.reason or "")


def test_missing_run_is_invalid_but_others_listable(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    _write(jobs, "norun.py", "__a2kay_job__ = {'name': 'x'}\n")
    _write(jobs, "good.py", "__a2kay_job__ = {'name': 'good'}\ndef run(ctx):\n    return 1\n")
    records = {r.path.stem: r for r in discover(jobs)}
    assert records["norun"].valid is False
    assert "run(ctx)" in (records["norun"].reason or "")
    assert records["good"].valid is True


def test_computed_metadata_is_rejected(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    _write(jobs, "dyn.py", "__a2kay_job__ = dict(name='dyn')\ndef run(ctx):\n    return 1\n")
    rec = discover(jobs)[0]
    # dict(...) is a call, not a literal — literal_eval rejects it.
    assert rec.valid is False


def test_metadata_read_from_an_annotated_assignment(tmp_path: Path) -> None:
    """`__a2kay_job__: dict[str, Any] = {...}` is discovered like a bare assignment.

    A typed manifest is an `ast.AnnAssign`, not an `ast.Assign`. Reading only the
    latter made an annotation silently un-discover the job — a job file that looks
    correct and never runs.
    """
    jobs = tmp_path / "jobs"
    _write(
        jobs,
        "typed.py",
        "from typing import Any\n"
        '__a2kay_job__: dict[str, Any] = {"name": "typed-job", "schedule": "5m", "triggers": []}\n'
        "def run(ctx: Any) -> dict[str, Any]:\n    return {}\n",
    )
    records = discover(jobs)
    assert len(records) == 1
    assert records[0].valid is True
    assert records[0].meta is not None
    assert records[0].meta.name == "typed-job"
