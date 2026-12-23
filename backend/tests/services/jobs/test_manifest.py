"""AST job discovery never executes job code (a2kay-jobs / job-runtime)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.jobs.manifest import bundled_jobs_dir, discover

if TYPE_CHECKING:
    from pathlib import Path


def _write(jobs_dir: Path, name: str, body: str) -> Path:
    jobs_dir.mkdir(parents=True, exist_ok=True)
    p = jobs_dir / name
    p.write_text(body, encoding="utf-8")
    return p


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


def test_an_empty_schedule_or_model_is_no_value(tmp_path: Path) -> None:
    """`""` is "wrote nothing" (`opt_str`), same as leaving the key out — not a
    schedule or model name that happens to be empty."""
    jobs = tmp_path / "jobs"
    _write(jobs, "j.py", '__a2kay_job__ = {"schedule": "", "llm_model": ""}\ndef run(ctx):\n    return {}\n')
    (record,) = discover(jobs)
    assert record.meta is not None
    assert record.meta.schedule is None
    assert record.meta.llm_model is None


def test_an_unreadable_file_is_listed_as_invalid(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    jobs.mkdir()
    (jobs / "bad.py").write_bytes(b"\xff\xfe\x00")
    _write(jobs, "good.py", '__a2kay_job__ = {"name": "good"}\ndef run(ctx):\n    return {}\n')
    records = {r.path.stem: r for r in discover(jobs)}
    assert records["good"].valid
    assert not records["bad"].valid
    assert records["bad"].reason is not None and records["bad"].reason.startswith("unparseable:")


#: a2kay's own jobs. A moved or mis-resolved folder lists nothing and raises nothing, so the names are stated.
SHIPPED = ("adopt_inbox", "attribute_calls", "import_calls", "match_evidence", "project_attachment", "read_the_call", "write_call_minutes")


def test_the_bundled_jobs_are_found() -> None:
    assert {r.path.stem for r in discover(bundled_jobs_dir()) if not r.path.name.startswith("_")} == set(SHIPPED)
