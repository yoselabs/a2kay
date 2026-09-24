"""AST job discovery never executes job code (a2kay-jobs / job-runtime)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.jobs.manifest import discover

if TYPE_CHECKING:
    from pathlib import Path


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


def test_a_malformed_timeout_does_not_take_down_the_directory(tmp_path: Path) -> None:
    """A bad `timeout_seconds` falls back to the default; its neighbours still list.

    The file reader caught only `OSError`/`SyntaxError`, and `discover` is a list
    comprehension — so a `ValueError` out of `int()` used to escape and make the whole
    jobs dir undiscoverable. `scheduler.tick` and `jobs_for_event` both call `discover`
    directly, so one typo stopped every scheduled and triggered job. `"5m"` is the
    easy typo: `schedule` one line above takes exactly that form.
    """
    jobs = tmp_path / "jobs"
    for name, value in [("bad", '"5m"'), ("zero", "0"), ("neg", "-5"), ("frac", "1.5"), ("flag", "True")]:
        _write(jobs, f"{name}.py", f'__a2kay_job__ = {{"name": "{name}", "timeout_seconds": {value}}}\ndef run(ctx):\n    return {{}}\n')
    _write(jobs, "good.py", '__a2kay_job__ = {"name": "good", "timeout_seconds": 60}\ndef run(ctx):\n    return {}\n')

    records = {r.path.stem: r for r in discover(jobs)}
    assert len(records) == 6, "one malformed job must not hide the rest of the directory"
    assert all(r.valid for r in records.values())
    assert records["good"].meta is not None and records["good"].meta.timeout_seconds == 60
    for name in ("bad", "zero", "neg", "frac", "flag"):
        meta = records[name].meta
        assert meta is not None and meta.timeout_seconds == 300, f"{name} should fall back to the default"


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
