"""The MCP connect-time `intro` pitch (a2kay-server-instructions).

a2kay populates the advisory MCP `server.instructions` field (a2kit's
`mcp.instructions`) with a fixed "call `intro` first" pitch so clients that
surface it orient a cold agent at connect time. It is best-effort and additive:
an `A2KIT_MCP__INSTRUCTIONS` env override wins (env beats code, ADR 0022), the
pitch reads no files, and discovery via `intro` works regardless.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from a2kay.app import app_from_components, build_components


def _build_app(tmp_path: Path) -> Any:
    components = build_components("instr-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    return app_from_components(components), components


def test_default_pitch_is_populated_and_mentions_intro(tmp_path: Path) -> None:
    app, _ = _build_app(tmp_path)
    instructions = app.config.mcp.instructions
    assert instructions, "default connect-time pitch should be populated"
    assert "intro" in instructions.lower()


def test_env_override_wins_over_default(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("A2KIT_MCP__INSTRUCTIONS", "CUSTOM OPERATOR PITCH")
    app, _ = _build_app(tmp_path)
    assert app.config.mcp.instructions == "CUSTOM OPERATOR PITCH"


def test_pitch_does_not_read_prompt_md(tmp_path: Path) -> None:
    # No .a2kay/prompt.md authored beyond the bootstrap stub; deleting it must
    # not affect the pitch (the pitch is a fixed constant, not sourced from it).
    _, components = _build_app(tmp_path)
    prompt = components.layout.prompt_path
    if prompt.exists():
        prompt.unlink()
    app2 = app_from_components(build_components("instr-test-2", vault_root=tmp_path / "vault", config_root=tmp_path / "config"))
    assert app2.config.mcp.instructions, "pitch is populated regardless of prompt.md presence"


def test_intro_still_works_with_pitch_populated(tmp_path: Path) -> None:
    # The pitch is additive: discovery via intro is unchanged.
    _, components = _build_app(tmp_path)
    out = asyncio.run(components.meta_router.intro())
    assert out is not None
    # intro returns a typed manifest with the discovery sections.
    assert hasattr(out, "ontology")
