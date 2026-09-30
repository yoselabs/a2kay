"""jobsdk args-over-stdin dispatch (jobs-on-demand-args D-1/D-2).

The harness reads the child's stdin once at startup, parses it as JSON (empty →
no args), and dispatches by ``run``'s signature: a ``run(ctx, args)`` job gets
the parsed object (or ``{}`` when none was sent), a ``run(ctx)`` job is called
exactly as before regardless of what was piped in. Arguments arrive over stdin,
never the environment.
"""

from __future__ import annotations

import io
from typing import TYPE_CHECKING, Any

from a2kay.app import init_vault
from a2kay.jobsdk import main as jobsdk

if TYPE_CHECKING:
    from pathlib import Path

# A two-arg job: echoes back the args it was handed (and their type name).
_ARGS_JOB = "__a2kay_job__ = {'name': 'echo'}\ndef run(ctx, args):\n    return {'args': args, 'type': type(args).__name__}\n"

# A one-arg job: must be called run(ctx) untouched even if args are piped in.
_LEGACY_JOB = "__a2kay_job__ = {'name': 'legacy'}\ndef run(ctx):\n    return 'no-args'\n"

# The same opt-in, spelled with *args (a2kay-z4c). Python allows it; the reader must too.
_VAR_ARGS_JOB = "__a2kay_job__ = {'name': 'star'}\ndef run(ctx, *args):\n    return {'args': args[0] if args else None}\n"

# `*args` alone, with no `ctx` before it — still two positional slots available.
_ONLY_VAR_ARGS_JOB = "__a2kay_job__ = {'name': 'onlystar'}\ndef run(*args):\n    return {'count': len(args)}\n"


def _write(tmp_path: Path, name: str, src: str) -> Path:
    p = tmp_path / f"{name}.py"
    p.write_text(src, encoding="utf-8")
    return p


def _run_standalone(monkeypatch: Any, job: Path, tmp_path: Path, stdin_text: str) -> dict:
    monkeypatch.delenv("A2KAY_SPOKE_URL", raising=False)
    monkeypatch.delenv("A2KAY_SPOKE_TOKEN", raising=False)
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin_text))
    init_vault("t", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    return jobsdk.run_job_file(job, instance="t", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def test_two_arg_job_receives_the_parsed_dict(tmp_path: Path, monkeypatch: Any) -> None:
    job = _write(tmp_path, "echo", _ARGS_JOB)
    payload = _run_standalone(monkeypatch, job, tmp_path, '{"path": "raw/x.pdf"}')
    assert payload["status"] == "success", payload
    assert payload["result"]["args"] == {"path": "raw/x.pdf"}
    assert payload["result"]["type"] == "dict"


def test_two_arg_job_gets_empty_dict_when_no_args_sent(tmp_path: Path, monkeypatch: Any) -> None:
    job = _write(tmp_path, "echo", _ARGS_JOB)
    payload = _run_standalone(monkeypatch, job, tmp_path, "")
    assert payload["status"] == "success", payload
    assert payload["result"]["args"] == {}
    assert payload["result"]["type"] == "dict"


def test_legacy_one_arg_job_is_called_unchanged_with_args_piped(tmp_path: Path, monkeypatch: Any) -> None:
    job = _write(tmp_path, "legacy", _LEGACY_JOB)
    payload = _run_standalone(monkeypatch, job, tmp_path, '{"path": "ignored"}')
    assert payload["status"] == "success", payload
    assert payload["result"] == "no-args"


def test_legacy_one_arg_job_is_unchanged_without_args(tmp_path: Path, monkeypatch: Any) -> None:
    job = _write(tmp_path, "legacy", _LEGACY_JOB)
    payload = _run_standalone(monkeypatch, job, tmp_path, "")
    assert payload["status"] == "success", payload
    assert payload["result"] == "no-args"


def test_a_star_args_job_receives_its_args(tmp_path: Path, monkeypatch: Any) -> None:
    """`def run(ctx, *args)` is the same opt-in, spelled differently (a2kay-z4c).

    The signature reader counted only POSITIONAL_ONLY and POSITIONAL_OR_KEYWORD, so this
    job reported "wants no args", ran, and had its arguments dropped — success status,
    no warning, no argument. AGENTS.md §2: a reader over source accepts every spelling
    the language allows.
    """
    job = _write(tmp_path, "star", _VAR_ARGS_JOB)
    payload = _run_standalone(monkeypatch, job, tmp_path, '{"path": "raw/x.pdf"}')
    assert payload["status"] == "success", payload
    assert payload["result"]["args"] == {"path": "raw/x.pdf"}


def test_a_bare_star_args_job_receives_its_args(tmp_path: Path, monkeypatch: Any) -> None:
    job = _write(tmp_path, "onlystar", _ONLY_VAR_ARGS_JOB)
    payload = _run_standalone(monkeypatch, job, tmp_path, '{"k": 1}')
    assert payload["status"] == "success", payload
    assert payload["result"]["count"] == 2, "ctx AND args, both through *args"


def test_args_come_from_stdin_not_the_environment(tmp_path: Path, monkeypatch: Any) -> None:
    # A job that reads the env would find nothing; args must arrive via stdin.
    job = _write(
        tmp_path,
        "envcheck",
        "import os\n"
        "__a2kay_job__ = {'name': 'envcheck'}\n"
        "def run(ctx, args):\n"
        "    return {'args': args, 'env_args': os.environ.get('A2KAY_JOB_ARGS')}\n",
    )
    payload = _run_standalone(monkeypatch, job, tmp_path, '{"k": 1}')
    assert payload["status"] == "success", payload
    assert payload["result"]["args"] == {"k": 1}
    assert payload["result"]["env_args"] is None
