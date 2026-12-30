from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_proc.run import DEFAULT_MAX_ARGS_BYTES

from a2kay.app import init_vault
from a2kay.core.typed_errors import JobInvalidError
from a2kay.services.jobs import run_job
from a2kay.services.jobs.trust import TrustStore
from tests._helpers import as_map, write_job

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout


def _layout(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _trust(layout: VaultLayout) -> None:
    TrustStore(layout.trust_path).grant(layout.vault_root, layout.jobs_dir)


def test_args_reach_the_child_over_stdin(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    write_job(
        layout,
        "echo",
        "__a2kay_job__ = {'name': 'echo', 'timeout_seconds': 60}\ndef run(ctx, args):\n    return {'got': args}\n",
    )
    _trust(layout)
    result = run_job(layout, "echo", args={"path": "raw/x.pdf"})
    assert result.status == "success", result.error
    assert result.result == {"got": {"path": "raw/x.pdf"}}


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["not", "a", "dict"], id="non_dict"),
        pytest.param({"blob": "x" * (DEFAULT_MAX_ARGS_BYTES + 10)}, id="oversized"),
    ],
)
def test_invalid_args_are_refused_before_spawning(tmp_path: Path, args: object) -> None:
    layout = _layout(tmp_path)
    sentinel = tmp_path / "RAN"
    write_job(
        layout,
        "j",
        f"from pathlib import Path\n__a2kay_job__ = {{'name': 'j', 'timeout_seconds': 60}}\n"
        f"def run(ctx, args):\n    Path({str(sentinel)!r}).write_text('x')\n    return 1\n",
    )
    _trust(layout)
    with pytest.raises(JobInvalidError) as refused:
        run_job(layout, "j", args=args)  # type: ignore[arg-type]
    assert refused.value.details["check"] == "job_args_invalid"
    assert not sentinel.exists()


def test_standalone_path_still_works_with_no_args(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    write_job(
        layout,
        "plain",
        "__a2kay_job__ = {'name': 'plain', 'timeout_seconds': 60}\ndef run(ctx):\n    return 'ok'\n",
    )
    _trust(layout)
    result = run_job(layout, "plain")
    assert result.status == "success", result.error
    assert result.result == "ok"


def test_job_observes_its_configured_rlimits(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    write_job(
        layout,
        "limits",
        "import resource\n"
        "__a2kay_job__ = {\n"
        "    'name': 'limits', 'timeout_seconds': 60,\n"
        "    'resource_limits': {'file_size_bytes': 104857600, 'nproc': 8192},\n"
        "}\n"
        "def run(ctx):\n"
        "    fsize = resource.getrlimit(resource.RLIMIT_FSIZE)[0]\n"
        "    nproc = resource.getrlimit(resource.RLIMIT_NPROC)[0]\n"
        "    return {'fsize': fsize, 'nproc': nproc}\n",
    )
    _trust(layout)
    result = run_job(layout, "limits")
    assert result.status == "success", result.error
    assert as_map(result.result)["fsize"] == 100 * 1024 * 1024
    nproc = as_map(result.result)["nproc"]
    assert isinstance(nproc, int)
    assert nproc > 8192


def test_a_job_that_dies_without_a_result_keeps_the_end_of_its_traceback(tmp_path: Path) -> None:
    layout = _layout(tmp_path)
    write_job(
        layout,
        "dies",
        "__a2kay_job__ = {'name': 'dies', 'timeout_seconds': 60}\n"
        "class Gone(BaseException):\n    pass\n"
        "def run(ctx):\n    raise Gone('the harbor went away ' * 3 + 'last words')\n",
    )
    _trust(layout)
    result = run_job(layout, "dies")
    assert result.status == "failed"
    assert result.error is not None
    assert result.error.endswith("last words")
