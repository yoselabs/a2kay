"""The MCP connect-time `intro` pitch (a2kay-server-instructions).

a2kay populates the advisory MCP `server.instructions` field with a fixed "call
`intro` first" pitch so clients that surface it orient a cold agent at connect time.
The serve path resolves it via `serve._resolve_instructions`; it is best-effort and
additive: an `A2KAY_MCP_INSTRUCTIONS` env override wins (env beats code, ADR 0022),
the pitch reads no files, and discovery via `intro` works regardless.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from a2kay.app import build_components
from a2kay.serve import _resolve_instructions

if TYPE_CHECKING:
    from pathlib import Path


def test_default_pitch_is_populated_and_mentions_intro() -> None:
    instructions = _resolve_instructions()
    assert instructions, "default connect-time pitch should be populated"
    assert "intro" in instructions.lower()


def test_default_pitch_advertises_the_feedback_verb() -> None:
    # feedback-loop D6: the cold-start channel tells agents to report friction.
    instructions = _resolve_instructions().lower()
    assert "feedback" in instructions


def test_env_override_wins_over_default(monkeypatch: Any) -> None:
    monkeypatch.setenv("A2KAY_MCP_INSTRUCTIONS", "CUSTOM OPERATOR PITCH")
    assert _resolve_instructions() == "CUSTOM OPERATOR PITCH"


def test_pitch_does_not_read_prompt_md(tmp_path: Path) -> None:
    # The pitch is a fixed constant, not sourced from `.a2kay/prompt.md`; deleting
    # that file must not affect it.
    c = build_components("instr-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    prompt = c.layout.prompt_path
    if prompt.exists():
        prompt.unlink()
    assert _resolve_instructions(), "pitch is populated regardless of prompt.md presence"


def test_intro_still_works_with_pitch_populated(tmp_path: Path) -> None:
    # The pitch is additive: discovery via intro is unchanged.
    c = build_components("instr-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    out = asyncio.run(c.meta_router.intro())
    assert out is not None
    # intro returns a typed manifest with the discovery sections.
    assert hasattr(out, "ontology")
