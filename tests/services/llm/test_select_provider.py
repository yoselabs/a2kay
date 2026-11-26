"""a2kay provider selection over anyllm — registry policy + error translation."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from anyllm.providers._child import program
from anyllm.providers.claude_code_cli import ClaudeCodeCliAdapter

from a2kay.core.typed_errors import NoProviderError
from a2kay.services.llm import select_provider

if TYPE_CHECKING:
    from pathlib import Path


def test_select_provider_default_is_claude_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # no registry → default provider; force it "available" (the suite's hermetic env reports it unavailable)
    monkeypatch.setattr("anyllm.providers.claude_code_cli.ClaudeCodeCliAdapter.available", lambda _self: True)
    adapter = select_provider(tmp_path / "registry.yml")
    assert adapter.name == "claude-code-cli"


def test_select_provider_unknown_translates_to_no_provider(tmp_path: Path) -> None:
    reg = tmp_path / "registry.yml"
    reg.write_text("llm:\n  provider: made-up\n", encoding="utf-8")
    # anyllm raises AnyLLMError; a2kay translates it to its typed NoProviderError.
    with pytest.raises(NoProviderError):
        select_provider(reg)


def test_select_provider_unavailable_translates_to_no_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))  # no `claude` on it
    with pytest.raises(NoProviderError):
        select_provider(tmp_path / "registry.yml")


@pytest.fixture
def real_path_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite's hermetic env forces every CLI adapter unavailable; restore the real PATH check, minus the extra."""
    monkeypatch.setattr(ClaudeCodeCliAdapter, "available", lambda self: program("claude", self._env) is not None)


def _fake_claude(folder: Path) -> None:
    folder.mkdir(parents=True)
    exe = folder / "claude"
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    exe.chmod(0o755)


@pytest.mark.usefixtures("real_path_probe")
def test_select_provider_refusal_names_the_program_and_the_path_searched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))  # no ~/.local/bin/claude here
    with pytest.raises(NoProviderError) as info:
        select_provider(tmp_path / "registry.yml")
    text = f"{info.value} {info.value.hint}"
    assert "claude" in text
    assert "PATH" in text
    assert "/usr/bin:/bin" in text
    assert "llm.cli_dirs" in text  # tells the owner what to do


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
