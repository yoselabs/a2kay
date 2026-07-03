"""LLM adapter safety rules + provider selection (llm-adapter / ADR 0019)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from a2kay.core.typed_errors import LLMError, NoProviderError
from a2kay.services.llm import select_provider
from a2kay.services.llm.claude_code_cli import ClaudeCodeCliAdapter, build_argv, child_env


def test_argv_has_json_format_and_model_no_bare() -> None:
    argv = build_argv("hello", "claude-sonnet-4-6")
    assert "--output-format" in argv
    assert argv[argv.index("--output-format") + 1] == "json"
    assert "--model" in argv
    assert "--bare" not in argv  # non-negotiable: never force API-key auth


def test_argv_without_model() -> None:
    argv = build_argv("hello", None)
    assert "--model" not in argv
    assert "--bare" not in argv


def test_child_env_scrubs_anthropic_api_key() -> None:
    env = child_env({"ANTHROPIC_API_KEY": "sk-secret", "PATH": "/usr/bin", "HOME": "/h"})
    assert "ANTHROPIC_API_KEY" not in env  # the #37686 footgun
    assert env["PATH"] == "/usr/bin"


def test_complete_fails_loud_on_nonzero(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = ClaudeCodeCliAdapter()
    monkeypatch.setattr(adapter, "available", lambda: True)

    def _fake_run(*_a, **_k):
        return subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="credit exhausted")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    with pytest.raises(LLMError) as exc:
        adapter.complete("hi", model="m")
    assert "exited 1" in str(exc.value)


def test_complete_parses_json_result(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = ClaudeCodeCliAdapter()
    monkeypatch.setattr(adapter, "available", lambda: True)

    def _fake_run(*_a, **_k):
        return subprocess.CompletedProcess(args=[], returncode=0, stdout='{"result": "distilled summary"}', stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    assert adapter.complete("hi", model="m") == "distilled summary"


def test_complete_fails_on_non_json(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = ClaudeCodeCliAdapter()
    monkeypatch.setattr(adapter, "available", lambda: True)
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: subprocess.CompletedProcess([], 0, "not json", ""))
    with pytest.raises(LLMError):
        adapter.complete("hi")


def test_missing_cli_raises_before_running(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = ClaudeCodeCliAdapter()
    monkeypatch.setattr(adapter, "available", lambda: False)
    with pytest.raises(LLMError):
        adapter.complete("hi")


def test_select_provider_default_is_claude_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # no registry → default provider; force it "available"
    monkeypatch.setattr("a2kay.services.llm.claude_code_cli.shutil.which", lambda _n: "/usr/local/bin/claude")
    adapter = select_provider(tmp_path / "registry.yml")
    assert adapter.name == "claude-code-cli"


def test_select_provider_unknown_raises(tmp_path: Path) -> None:
    reg = tmp_path / "registry.yml"
    reg.write_text("llm:\n  provider: made-up\n", encoding="utf-8")
    with pytest.raises(NoProviderError):
        select_provider(reg)


def test_select_provider_unavailable_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("a2kay.services.llm.claude_code_cli.shutil.which", lambda _n: None)
    with pytest.raises(NoProviderError):
        select_provider(tmp_path / "registry.yml")
