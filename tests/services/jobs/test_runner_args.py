"""Runner: args validation + delivery over stdin, rlimits on the subprocess.

The runner validates ``args`` (must be a JSON object, serialized size ≤ the cap)
BEFORE spawning — an invalid payload never reaches a subprocess. Valid args are
piped to the child over stdin. The subprocess runs under ``setrlimit`` caps
(memory / file-size / process-count) applied by a ``preexec_fn``, defaulted by
a2kay and overridable per-job via ``resource_limits`` metadata.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import ValidationError
from a2kay.services.jobs import run_job
from a2kay.services.jobs.runner import _MAX_ARGS_BYTES
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from pathlib import Path


def _layout(tmp_path: Path) -> VaultLayout:
    return VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")


def _write_job(layout: VaultLayout, name: str, src: str) -> None:
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / f"{name}.py").write_text(src, encoding="utf-8")


def _trust(layout: VaultLayout) -> None:
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)


def test_args_reach_the_child_over_stdin(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_job(
        layout,
        "echo",
        "__a2kay_job__ = {'name': 'echo', 'timeout_seconds': 60}\ndef run(ctx, args):\n    return {'got': args}\n",
    )
    _trust(layout)
    result = run_job(layout, "echo", args={"path": "raw/x.pdf"})
    assert result.status == "success", result.error
    assert result.result == {"got": {"path": "raw/x.pdf"}}


def test_non_dict_args_are_refused_before_spawning(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "RAN"
    _write_job(
        layout,
        "j",
        f"from pathlib import Path\n__a2kay_job__ = {{'name': 'j', 'timeout_seconds': 60}}\n"
        f"def run(ctx, args):\n    Path({str(sentinel)!r}).write_text('x')\n    return 1\n",
    )
    _trust(layout)
    with pytest.raises(ValidationError):
        run_job(layout, "j", args=["not", "a", "dict"])  # type: ignore[arg-type]
    assert not sentinel.exists()  # never spawned


def test_oversized_args_are_refused_before_spawning(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "RAN"
    _write_job(
        layout,
        "j",
        f"from pathlib import Path\n__a2kay_job__ = {{'name': 'j', 'timeout_seconds': 60}}\n"
        f"def run(ctx, args):\n    Path({str(sentinel)!r}).write_text('x')\n    return 1\n",
    )
    _trust(layout)
    huge = {"blob": "x" * (_MAX_ARGS_BYTES + 10)}
    with pytest.raises(ValidationError):
        run_job(layout, "j", args=huge)
    assert not sentinel.exists()


def test_standalone_path_still_works_with_no_args(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    _write_job(
        layout,
        "plain",
        "__a2kay_job__ = {'name': 'plain', 'timeout_seconds': 60}\ndef run(ctx):\n    return 'ok'\n",
    )
    _trust(layout)
    result = run_job(layout, "plain")
    assert result.status == "success", result.error
    assert result.result == "ok"


def test_job_observes_its_configured_rlimits(tmp_path: Path) -> None:
    # A job reads its own getrlimit and reports the soft caps; they must match the
    # per-job resource_limits override the runner applied via preexec_fn.
    layout = _layout(tmp_path)
    _write_job(
        layout,
        "limits",
        # A distinctly non-default file-size cap (100 MiB, ≠ the 512 MiB default)
        # large enough that DirectCtx's DuckDB opens still succeed, plus a small
        # nproc cap the job reads back via getrlimit.
        "import resource\n"
        "__a2kay_job__ = {\n"
        "    'name': 'limits', 'timeout_seconds': 60,\n"
        "    'resource_limits': {'file_size_bytes': 104857600, 'nproc': 64},\n"
        "}\n"
        "def run(ctx):\n"
        "    fsize = resource.getrlimit(resource.RLIMIT_FSIZE)[0]\n"
        "    nproc = resource.getrlimit(resource.RLIMIT_NPROC)[0]\n"
        "    return {'fsize': fsize, 'nproc': nproc}\n",
    )
    _trust(layout)
    result = run_job(layout, "limits")
    assert result.status == "success", result.error
    assert result.result["fsize"] == 100 * 1024 * 1024
    assert result.result["nproc"] == 64


def test_job_exceeding_file_size_limit_fails_cleanly(tmp_path: Path) -> None:
    # RLIMIT_FSIZE is the portable, deterministic assertion (macOS + Linux). A job
    # that writes past its file-size cap dies (SIGXFSZ) and is reported as a
    # failed run; the parent (this process) survives and can keep running jobs.
    # The cap (16 MiB) is comfortably above DirectCtx's DuckDB scaffolding writes
    # yet far below the 64 MiB file the job attempts.
    layout = _layout(tmp_path)
    _write_job(
        layout,
        "fatfile",
        "__a2kay_job__ = {\n"
        "    'name': 'fatfile', 'timeout_seconds': 60,\n"
        "    'resource_limits': {'file_size_bytes': 16777216},\n"
        "}\n"
        "import os\n"
        "def run(ctx):\n"
        "    target = os.path.join(os.environ['A2KAY_VAULT'], 'big.bin')\n"
        "    with open(target, 'wb') as f:\n"
        "        f.write(b'x' * 67108864)\n"
        "        f.flush()\n"
        "    return 'should-not-reach'\n",
    )
    # Both jobs written BEFORE trust — adding a job after grant would rehash the
    # jobs dir and invalidate the grant.
    _write_job(
        layout,
        "after",
        "__a2kay_job__ = {'name': 'after', 'timeout_seconds': 60}\ndef run(ctx):\n    return 'alive'\n",
    )
    _trust(layout)

    result = run_job(layout, "fatfile")
    assert result.status != "success", result.result

    # The serve/parent process is unaffected: another job runs fine right after.
    # (Re-trust because the first DirectCtx run installs the bootstrap jobs into
    # the jobs dir, rehashing the trust grant — orthogonal to this scenario.)
    _trust(layout)
    ok = run_job(layout, "after")
    assert ok.status == "success", ok.error
    assert ok.result == "alive"
