from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.services.jobs.manifest import JobMeta, bundled_jobs_dir, discover, pack_jobs_dirs

if TYPE_CHECKING:
    from pathlib import Path


def _write(jobs_dir: Path, name: str, body: str) -> Path:
    jobs_dir.mkdir(parents=True, exist_ok=True)
    p = jobs_dir / name
    p.write_text(body, encoding="utf-8")
    return p


def test_metadata_read_without_execution(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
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
    assert records["bad"].reason is not None
    assert records["bad"].reason.startswith("unparseable:")


SHIPPED = ("adopt_inbox", "attribute_calls", "import_calls", "match_evidence", "project_attachment", "read_the_call", "write_call_minutes")


def test_the_bundled_jobs_are_found() -> None:
    assert {r.path.stem for r in discover(bundled_jobs_dir()) if not r.path.name.startswith("_")} == set(SHIPPED)


@pytest.mark.parametrize(
    ("value", "expected"), [(True, True), (False, False), (None, True), (0, True), (1, True), ("false", True), ([], True), ({}, True)]
)
def test_claim_is_a_total_boolean_with_a_safe_default(value: object, expected: bool) -> None:
    assert JobMeta.model_validate({"name": "file-asks", "claim": value}).claim is expected
    assert JobMeta(name="file-asks").claim is True


def test_a_bad_claim_declaration_does_not_hide_a_job_or_its_siblings(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    _write(jobs, "asks.py", "__a2kay_job__ = {'name': 'file-asks', 'claim': 'no'}\ndef run(ctx):\n    return {}\n")
    _write(jobs, "local.py", "__a2kay_job__ = {'name': 'local-import', 'claim': False}\ndef run(ctx):\n    return {}\n")
    records = {record.meta.name: record for record in discover(jobs) if record.meta is not None}
    assert records["file-asks"].valid
    assert records["file-asks"].meta is not None
    assert records["file-asks"].meta.claim is True
    assert records["local-import"].valid
    assert records["local-import"].meta is not None
    assert records["local-import"].meta.claim is False


def test_only_machine_folder_jobs_opt_out_of_claims() -> None:
    local_jobs = {"import-calls", "import-agent-sessions", "archive-agent-sessions", "verify-agent-sessions"}
    records = [record for folder in (bundled_jobs_dir(), *pack_jobs_dirs()) for record in discover(folder)]
    metas = {record.meta.name: record for record in records if record.meta is not None}
    assert local_jobs <= metas.keys()
    for name, record in metas.items():
        assert record.meta is not None
        assert record.meta.claim is (name not in local_jobs)
        if name in local_jobs:
            assert record.fields["claim"] is False
    assert metas["adopt-inbox"].meta is not None
    assert metas["adopt-inbox"].meta.claim is True
