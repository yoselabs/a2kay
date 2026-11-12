"""The model call behind ctx.llm is a sealed, pure completion: the exact Claude CLI command line, environment and cwd (a2kay-txzo).

The runner is faked (`any_agent.run`); nothing here starts the CLI or reaches a model.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import any_agent

from a2kay.services.llm import select_provider

if TYPE_CHECKING:
    import pytest
    from any_agent import LaunchSpec

_SEALED_ARGV = [
    "-p",
    "--output-format",
    "json",
    "--safe-mode",
    "--setting-sources",
    "",
    "--tools",
    "",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--no-session-persistence",
    "--max-turns",
    "1",
    "--system-prompt",
    "",
]


def _fake_run(seen: list[LaunchSpec]) -> Any:
    def run(harness: Any, spec: LaunchSpec, _limit: int) -> SimpleNamespace:
        seen.append(spec)
        harness.evidence.final = {"result": "minutes"}
        seen_cwd.append((Path(spec.cwd), sorted(Path(spec.cwd).iterdir())))
        summary = SimpleNamespace(
            rc=0, vendor="", stderr="", work=None, facts=None, text="minutes", cost=0.0, res={"tokens": {"in": 7, "out": 3}}
        )
        return SimpleNamespace(summary=summary, timed_out=False, rc=0, stop="answer")

    return run


seen_cwd: list[tuple[Path, list[Path]]] = []


def test_completion_is_sealed_command_env_and_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[LaunchSpec] = []
    seen_cwd.clear()
    monkeypatch.setattr("anyllm.providers.claude_code_cli.ClaudeCodeCliAdapter.available", lambda _self: True)
    monkeypatch.setattr("anyllm.providers.claude_code_cli.shutil.which", lambda _n: "/opt/bin/claude")
    monkeypatch.setattr(any_agent, "run", _fake_run(seen))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-never-used")
    monkeypatch.setenv("CLAUDE_CODE_SIMPLE", "1")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)

    text = select_provider(tmp_path / "registry.yml").complete("PROMPT BODY")

    assert text == "minutes"
    (spec,) = seen
    # exact command line: no --bare (that would leave the login), no default prompt, no tools, no settings, no hooks, no MCP, one turn;
    # no --model because the job names none, so the account default applies
    assert spec.argv == ["/opt/bin/claude", *_SEALED_ARGV]
    assert spec.stdin == "PROMPT BODY"
    # environment: the subscription login stays (HOME), API-key and bare-mode variables are gone
    assert spec.env["HOME"] == str(tmp_path / "home")
    assert "ANTHROPIC_API_KEY" not in spec.env
    assert "CLAUDE_CODE_SIMPLE" not in spec.env
    # cwd: an empty directory of its own (no CLAUDE.md / .mcp.json to discover), removed afterwards
    cwd, contents = seen_cwd[0]
    assert cwd != tmp_path
    assert contents == []
    assert not cwd.exists()


def test_a_named_model_is_the_only_flag_added(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[LaunchSpec] = []
    seen_cwd.clear()
    monkeypatch.setattr("anyllm.providers.claude_code_cli.ClaudeCodeCliAdapter.available", lambda _self: True)
    monkeypatch.setattr("anyllm.providers.claude_code_cli.shutil.which", lambda _n: "/opt/bin/claude")
    monkeypatch.setattr(any_agent, "run", _fake_run(seen))

    select_provider(tmp_path / "registry.yml").complete("p", model="claude-sonnet-5-5")

    assert seen[0].argv == ["/opt/bin/claude", *_SEALED_ARGV, "--model", "claude-sonnet-5-5"]
