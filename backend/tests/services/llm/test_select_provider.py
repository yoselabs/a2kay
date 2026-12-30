from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_llm.providers._child import program
from any_llm.providers.claude_code_cli import ClaudeCodeCliAdapter
from any_llm.providers.codex_cli import CodexCliAdapter

from a2kay.core.typed_errors import NoProviderError
from a2kay.services.llm import select_provider

if TYPE_CHECKING:
    from pathlib import Path


def test_select_provider_default_is_claude_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("any_llm.providers.claude_code_cli.ClaudeCodeCliAdapter.available", lambda _self: True)
    adapter = select_provider(tmp_path / "registry.yml")
    assert adapter.name == "claude-code-cli"


def test_select_provider_unknown_translates_to_no_provider(tmp_path: Path) -> None:
    reg = tmp_path / "registry.yml"
    reg.write_text("llm:\n  provider: made-up\n", encoding="utf-8")
    with pytest.raises(NoProviderError):
        select_provider(reg)


def test_select_provider_unavailable_translates_to_no_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(NoProviderError):
        select_provider(tmp_path / "registry.yml")


@pytest.fixture
def real_path_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ClaudeCodeCliAdapter, "available", lambda self: program("claude", self._env) is not None)


def _fake_claude(folder: Path) -> None:
    folder.mkdir(parents=True)
    exe = folder / "claude"
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    exe.chmod(0o755)


@pytest.mark.usefixtures("real_path_probe")
def test_select_provider_refusal_names_the_program_and_the_path_searched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    with pytest.raises(NoProviderError) as info:
        select_provider(tmp_path / "registry.yml")
    text = f"{info.value} {info.value.hint}"
    assert "claude" in text
    assert "PATH" in text
    assert "/usr/bin:/bin" in text
    assert "llm.cli_dirs" in text


@pytest.mark.usefixtures("real_path_probe")
def test_select_provider_finds_claude_in_the_users_local_bin_when_path_lacks_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    _fake_claude(home / ".local" / "bin")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(home))
    assert select_provider(tmp_path / "registry.yml").name == "claude-code-cli"


@pytest.mark.usefixtures("real_path_probe")
def test_select_provider_finds_claude_in_a_configured_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_claude(tmp_path / "tools")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    reg = tmp_path / "registry.yml"
    reg.write_text(f"llm:\n  cli_dirs:\n    - {tmp_path / 'tools'}\n", encoding="utf-8")
    assert select_provider(reg).name == "claude-code-cli"


@pytest.mark.usefixtures("real_path_probe")
def test_select_provider_leaves_the_process_environment_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    _fake_claude(home / ".local" / "bin")
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(home))
    select_provider(tmp_path / "registry.yml")
    import os  # noqa: PLC0415

    assert os.environ["PATH"] == "/usr/bin:/bin"


def test_a_jobs_own_provider_wins_over_the_registrys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("any_llm.providers.codex_cli.CodexCliAdapter.available", lambda _self: True)
    monkeypatch.setattr("any_llm.providers.claude_code_cli.ClaudeCodeCliAdapter.available", lambda _self: True)
    reg = tmp_path / "registry.yml"
    reg.write_text("llm:\n  provider: claude-code-cli\n", encoding="utf-8")
    assert select_provider(reg).name == "claude-code-cli"
    assert select_provider(reg, "codex-cli").name == "codex-cli"


def test_codex_is_found_in_a_configured_folder_when_path_lacks_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(CodexCliAdapter, "available", lambda self: program("codex", self._env) is not None)
    tools = tmp_path / "tools"
    tools.mkdir()
    exe = tools / "codex"
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    exe.chmod(0o755)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    reg = tmp_path / "registry.yml"
    with pytest.raises(NoProviderError) as info:
        select_provider(reg, "codex-cli")
    assert "`codex`" in str(info.value)
    reg.write_text(f"llm:\n  cli_dirs:\n    - {tools}\n", encoding="utf-8")
    assert select_provider(reg, "codex-cli").name == "codex-cli"


@pytest.mark.parametrize(("provider", "harness"), [("claude-code-cli", "ClaudeHarness"), ("codex-cli", "CodexHarness")])
@pytest.mark.parametrize("logged_in", [True, False, None])
def test_scheduled_selection_refuses_only_definite_logged_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: str, harness: str, logged_in: bool | None
) -> None:
    def available(_adapter: object) -> bool:
        return True

    monkeypatch.setattr(ClaudeCodeCliAdapter, "available", available)
    monkeypatch.setattr(CodexCliAdapter, "available", available)
    probes: list[float] = []

    def probe(_self: object, *, timeout: float) -> tuple[bool | None, str]:
        probes.append(timeout)
        return logged_in, "Fictional login status"

    monkeypatch.setattr(f"any_agent.{harness}.login_probe", probe)
    reg = tmp_path / "registry.yml"
    assert select_provider(reg, provider).name == provider
    assert probes == []
    if logged_in is not False:
        assert select_provider(reg, provider, require_login=True).name == provider
    else:
        with pytest.raises(NoProviderError, match="login"):
            select_provider(reg, provider, require_login=True)
    assert probes == [3.0]
