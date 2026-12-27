"""Capability-only MCP connection advertising (ADR 0068), with an explicit operator override."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from fastmcp import Client

from a2kay.serve import build_serve_server, resolve_instructions
from a2kay.services.discovery.sections import PITCH_MAX
from tests._helpers import as_str
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from a2kay.app import Components


def _vault(tmp_path: Path) -> Components:
    # The numbered test plugin: it has the `org` kind an employer links to.
    return init_and_build("instr-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _with_kernel(c: Components) -> None:
    asyncio.run(c.entity_router.create(type_="org", title="Acme", id_="7"))
    asyncio.run(c.entity_router.create(type_="org", title="Fabrikam", id_="8"))
    asyncio.run(
        c.entity_router.create(
            type_="profile",
            id_="me",
            title="Robin Vale",
            fields={"legal_name": "Robin Q. Vale-Smythe", "role": "Engineer", "employer": ["[[org/7]]", "[[org/8]]"]},
            body="Private notes nobody else reads.",
        )
    )


def test_the_pitch_never_injects_the_kernel_title_role_or_employer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    c = _vault(tmp_path)
    _with_kernel(c)
    text = resolve_instructions(c)
    assert "Robin Vale" not in text
    assert "Engineer" not in text
    assert "Acme" not in text
    assert "Fabrikam" not in text
    assert "Vale-Smythe" not in text, "never the legal name"
    assert "Private notes" not in text, "never the kernel's body"
    assert "intro" in text
    assert "feedback" in text
    assert len(text) <= PITCH_MAX


def test_without_a_kernel_the_pitch_still_advertises_capabilities(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    text = resolve_instructions(_vault(tmp_path))
    assert "No owner profile" not in text
    assert "find" in text and "read" in text
    assert "first" not in text
    assert "intro" in text
    assert len(text) <= PITCH_MAX


def test_the_pitch_teaches_no_path_conventions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    text = resolve_instructions(_vault(tmp_path)).lower()
    assert "path" not in text
    assert "id and path conventions" not in text
    assert "type/id" in text


def test_the_pitch_names_the_web_link_for_a_server_that_has_a_web_address(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """a2kay-x7av: a standing instruction is followed as well as a link on each write (9 of 9 in a probe), at no cost per write."""
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    text = resolve_instructions(_vault(tmp_path), web_url="http://127.0.0.1:7842")
    assert "[type/id](http://127.0.0.1:7842/e/type/id)" in text
    assert len(text) <= PITCH_MAX
    assert "/e/" not in resolve_instructions(_vault(tmp_path)), "stdio has no web UI: nothing to link to"


def test_env_override_wins_over_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("A2KAY_MCP_INSTRUCTIONS", "CUSTOM OPERATOR PITCH")
    assert resolve_instructions(_vault(tmp_path)) == "CUSTOM OPERATOR PITCH"
    assert resolve_instructions(_vault(tmp_path), web_url="http://127.0.0.1:7842") == "CUSTOM OPERATOR PITCH"


def test_pitch_does_not_read_prompt_md(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    c = _vault(tmp_path)
    before = resolve_instructions(c)
    c.layout.prompt_path.write_text("SOMETHING ELSE ENTIRELY\n", encoding="utf-8")
    assert resolve_instructions(c) == before


def test_the_served_session_carries_the_pitch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    c = _vault(tmp_path)
    _with_kernel(c)
    server = build_serve_server(c, transport="stdio", host="127.0.0.1")

    async def _init() -> str | None:
        async with Client(server) as client:
            return client.initialize_result.instructions if client.initialize_result else None

    served = asyncio.run(_init())
    assert served is not None
    assert "Robin Vale" not in served
    assert "find" in served and "read" in served


def test_the_pitch_says_where_a2kay_skills_come_from_and_that_the_clients_own_are_separate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("A2KAY_MCP_INSTRUCTIONS", raising=False)
    text = resolve_instructions(_vault(tmp_path))
    assert 'find(type="skill", text=' in text, "an agent searches a2kay skills by the task"
    assert 'read(ref="skill/' in text, "and loads one with read"
    assert "client's own skills" in text, "a local skill is not an a2kay skill"
    assert "task matches" in text, "when to look, not only how to load"
    assert len(text) <= PITCH_MAX


def test_the_intro_description_names_a2kay_skills_for_clients_that_drop_the_instructions(tmp_path: Path) -> None:
    from tests.contracts._surface import tool_list  # noqa: PLC0415 — only this test reads the served tool list

    intro = next(t for t in tool_list(_vault(tmp_path)) if t["name"] == "intro")
    assert "skills (a2kay's own" in as_str(intro["description"])
