"""The MCP connect-time instructions, with the owner line (discovery-handshake, mcp-wire-v2 D9).

a2kay populates the advisory MCP ``server.instructions`` field so clients that surface it
orient a cold agent at connect time: who the owner is (from the profile kernel only), that
entities are addressed ``type/id``, to call ``intro`` first and to report friction with
``feedback``. Deterministic, at most 600 characters, never read from ``.a2kay/prompt.md``,
and an ``A2KAY_MCP_INSTRUCTIONS`` env value wins (env beats code, ADR 0022).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from fastmcp import Client

from a2kay.serve import build_serve_server, resolve_instructions
from a2kay.services.discovery import PITCH_MAX
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _vault(tmp_path: Path) -> Components:
    # The `k` pack: it has the `company` kind an employer links to.
    return init_and_build("instr-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")


def _with_kernel(c: Components) -> None:
    asyncio.run(c.entity_router.create(type_="company", title="Acme", id_="7"))
    asyncio.run(
        c.entity_router.create(
            type_="profile",
            id_="me",
            title="Robin Vale",
            fields={"legal_name": "Robin Q. Vale-Smythe", "role": "Engineer", "employer": "[[company/7]]"},
            body="Private notes nobody else reads.",
        )
    )


def test_the_owner_line_names_the_kernel_title_role_and_employer(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    c = _vault(tmp_path)
    _with_kernel(c)
    text = resolve_instructions(c)
    assert "Robin Vale" in text
    assert "Engineer" in text
    assert "Acme" in text
    assert "Vale-Smythe" not in text, "never the legal name"
    assert "Private notes" not in text, "never the kernel's body"
    assert "`intro`" in text
    assert "`feedback`" in text
    assert len(text) <= PITCH_MAX


def test_without_a_kernel_the_line_says_so_and_names_intro(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    text = resolve_instructions(_vault(tmp_path))
    assert "No owner profile yet" in text
    assert "`intro`" in text
    assert len(text) <= PITCH_MAX


def test_the_pitch_teaches_no_path_conventions(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    text = resolve_instructions(_vault(tmp_path)).lower()
    assert "path" not in text
    assert "id and path conventions" not in text
    assert "type/id" in text


def test_env_override_wins_over_default(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("A2KAY_MCP_INSTRUCTIONS", "CUSTOM OPERATOR PITCH")
    assert resolve_instructions(_vault(tmp_path)) == "CUSTOM OPERATOR PITCH"


def test_pitch_does_not_read_prompt_md(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    c = _vault(tmp_path)
    before = resolve_instructions(c)
    c.layout.prompt_path.write_text("SOMETHING ELSE ENTIRELY\n", encoding="utf-8")
    assert resolve_instructions(c) == before


def test_the_served_session_carries_the_pitch(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    c = _vault(tmp_path)
    _with_kernel(c)
    server = build_serve_server(c, transport="stdio", host="127.0.0.1")

    async def _init() -> str | None:
        async with Client(server) as client:
            return client.initialize_result.instructions if client.initialize_result else None

    served = asyncio.run(_init())
    assert served is not None
    assert "Robin Vale" in served


def test_intro_still_works_with_pitch_populated(tmp_path: Path) -> None:
    # The pitch is additive: discovery via intro is unchanged.
    c = _vault(tmp_path)
    out = asyncio.run(c.meta_router.intro())
    assert out.ontology is not None
