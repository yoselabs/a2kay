"""Job metadata ``resource_limits`` is discovered statically (jobs-on-demand-args).

The override block is parsed by AST like every other job-meta field — no import,
no exec — and validated (recognized keys, positive ints). It reaches the spawn
via ``record.meta.resource_limits``.
"""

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


def test_resource_limits_read_without_execution(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    sentinel = tmp_path / "EXECUTED"
    _write(
        jobs,
        "convert.py",
        f"from pathlib import Path\n"
        f"Path({str(sentinel)!r}).write_text('ran')\n"
        "__a2kay_job__ = {\n"
        "    'name': 'convert', 'timeout_seconds': 120,\n"
        "    'resource_limits': {'memory_bytes': 4294967296, 'file_size_bytes': 104857600, 'nproc': 32},\n"
        "}\n"
        "def run(ctx, args):\n    return {}\n",
    )
    rec = discover(jobs)[0]
    assert rec.valid is True
    assert rec.meta is not None
    assert rec.meta.resource_limits == {
        "memory_bytes": 4294967296,
        "file_size_bytes": 104857600,
        "nproc": 32,
    }
    assert not sentinel.exists()  # never executed


def test_absent_resource_limits_defaults_to_empty(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    _write(jobs, "plain.py", "__a2kay_job__ = {'name': 'plain'}\ndef run(ctx):\n    return 1\n")
    rec = discover(jobs)[0]
    assert rec.meta is not None
    assert rec.meta.resource_limits == {}


def test_malformed_resource_limits_entries_are_dropped(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    _write(
        jobs,
        "messy.py",
        "__a2kay_job__ = {\n"
        "    'name': 'messy',\n"
        "    'resource_limits': {\n"
        "        'file_size_bytes': 4096,\n"  # valid
        "        'nproc': -1,\n"  # non-positive → dropped
        "        'memory_bytes': 'lots',\n"  # non-int → dropped
        "        'bogus_key': 99,\n"  # unrecognized → dropped
        "    },\n"
        "}\n"
        "def run(ctx):\n    return 1\n",
    )
    rec = discover(jobs)[0]
    assert rec.meta is not None
    assert rec.meta.resource_limits == {"file_size_bytes": 4096}


def test_non_dict_resource_limits_is_ignored(tmp_path: Path) -> None:
    jobs = tmp_path / "jobs"
    _write(
        jobs,
        "wrong.py",
        "__a2kay_job__ = {'name': 'wrong', 'resource_limits': [1, 2, 3]}\ndef run(ctx):\n    return 1\n",
    )
    rec = discover(jobs)[0]
    assert rec.meta is not None
    assert rec.meta.resource_limits == {}
