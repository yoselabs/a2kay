"""What representative agent replies cost on the wire (a2kay-6cwt.1).

Each reply below is one call over the in-memory MCP client on a seeded throwaway vault, measured as what crosses the wire:
every text block plus a ``structured_content`` copy when one is sent. The ceilings pin today's size with a margin; a reply that
outgrows its ceiling fails with the number, so a change that makes replies bigger is a choice somebody wrote down.

``A2KAY_REPLY_REPORT=1 pytest tests/contracts/test_reply_budgets.py -s`` prints the table (bytes, and a rough token count at
3.5 bytes a token: a proxy, no tokenizer here).

The vault is synthetic (a project, a person, twelve decisions): its titles are shorter than a real vault's, so the figures are
for comparing a change against itself, not for what a real session spends. The real ones were measured on the live vault
(a2kay-6cwt notes).
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client

from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import structured
from tests.contracts._surface import components

if TYPE_CHECKING:
    from pathlib import Path

    from fastmcp.client.client import CallToolResult

#: Bytes per token, a rule of thumb for English and JSON text: a proxy for a report, never a gate.
_BYTES_PER_TOKEN = 3.5

#: ``name -> ceiling in bytes on the wire``: the size on 2026-11-12 with about 10% to spare.
CEILINGS: dict[str, int] = {
    "find_batch_six_questions_compact": 3800,
    "find_text_ten_rows_full": 3000,
    "find_type_twelve_rows_compact": 1000,
    "read_decision_plain": 700,
    "read_long_doc_outline": 500,
    "intro_default": 900,
    "intro_decision_write": 4100,
    "read_batch_four_refusals": 700,
}

#: For the record, not asserted: the same calls at b351f226, before a2kay-6cwt (wire bytes, text-only bytes). The wire halves
#: came from sending each reply once (.17); the text-only figures are what a host that reads the text block sends the model.
#: The base had no git identity in its build string, so its intro_default is about 24 B short.
BEFORE_A2KAY_6CWT: dict[str, tuple[int, int]] = {
    "find_batch_six_questions_compact": (12324, 6162),
    "find_text_ten_rows_full": (10856, 5428),
    "find_type_twelve_rows_compact": (2382, 1191),
    "read_decision_plain": (1380, 690),
    "read_long_doc_outline": (1446, 723),
    "intro_default": (1586, 793),
    "intro_decision_write": (7730, 3865),
    "read_batch_four_refusals": (1970, 985),
}

_QUESTIONS = ["harbor", "decision", "tide tables", "evidence", "cache the tide", "pilot"]


def _text_bytes(result: CallToolResult) -> int:
    """The reply's text blocks: what a host that reads the text sends the model."""
    return sum(len(getattr(b, "text", "").encode()) for b in result.content)


def _wire_bytes(result: CallToolResult) -> int:
    """Everything the reply sends: its text blocks, and its ``structured_content`` copy when it has one."""
    structured = result.structured_content
    copy = len(json.dumps(structured, separators=(",", ":"), ensure_ascii=False).encode()) if structured is not None else 0
    return _text_bytes(result) + copy


def _long_doc() -> str:
    sections = [
        f"## Section {n}\n\n" + ("The harbor plan covers tide tables, quay budgets and the pilot boat. " * 6) + "\n\n" for n in range(1, 9)
    ]
    return "".join(sections)


def measure(tmp_path: Path) -> dict[str, tuple[int, int]]:
    """``(wire bytes, text bytes)`` of each representative reply, by name."""
    c = components(tmp_path)

    async def _run() -> dict[str, tuple[int, int]]:
        sizes: dict[str, tuple[int, int]] = {}
        async with Client(fastmcp_server_from_components(c)) as client:

            async def call(name: str, args: dict[str, object], key: str | None = None) -> CallToolResult:
                result = await client.call_tool(name, args, raise_on_error=False)
                if key is not None:
                    sizes[key] = (_wire_bytes(result), _text_bytes(result))
                return result

            def ref_of(result: CallToolResult) -> str:
                return str(structured(result)["ref"])

            project = ref_of(await call("create", {"type": "project", "title": "Harbor migration", "body": _long_doc()}))
            await call("create", {"type": "person", "title": "Robin Vale", "id": "robin"})
            first = ""
            for n in range(12):
                made = await call(
                    "create",
                    {
                        "type": "decision",
                        "title": f"Cache the tide tables for the harbor, round {n}",
                        "parent": project,
                        "fields": {"decided_by": "person/robin", "source_lost": "fixture"},
                        "body": f"## Why\nThe harbor team asked for a decision on tide tables, round {n}. See [[person/robin|Robin]].\n",
                    },
                )
                first = first or ref_of(made)
            await c.retrieval.ensure_search(c.write_scope.guard)

            await call("find", {"queries": [{"text": q, "limit": 10} for q in _QUESTIONS]}, "find_batch_six_questions_compact")
            await call("find", {"text": "harbor tide tables decision", "limit": 10}, "find_text_ten_rows_full")
            await call("find", {"type": "decision", "limit": 12, "rows": "compact"}, "find_type_twelve_rows_compact")
            await call("read", {"ref": first}, "read_decision_plain")
            await call("read", {"ref": project, "outline": True}, "read_long_doc_outline")
            await call("intro", {}, "intro_default")
            await call("intro", {"kinds": ["decision"], "purpose": "write"}, "intro_decision_write")
            bad = [{"ref": first, "options": {"outline": True}} for _ in range(4)]
            await call("read", {"refs": bad}, "read_batch_four_refusals")
        return sizes

    return asyncio.run(_run())


def test_every_representative_reply_stays_inside_its_ceiling(tmp_path: Path) -> None:
    sizes = measure(tmp_path)
    if os.environ.get("A2KAY_REPLY_REPORT"):
        print()
        for name, (wire, text) in sizes.items():
            print(f"{name:40} wire {wire:6} B  text {text:6} B  ~{round(text / _BYTES_PER_TOKEN):5} tokens  ceiling {CEILINGS[name]}")
    assert set(sizes) == set(CEILINGS)
    over = {name: (wire, CEILINGS[name]) for name, (wire, _text) in sizes.items() if wire > CEILINGS[name]}
    assert over == {}, f"a reply outgrew its ceiling (bytes, ceiling): {over}. Raise it on purpose, and say why in the commit."


@pytest.mark.parametrize("name", sorted(CEILINGS))
def test_a_ceiling_is_not_slack(name: str, tmp_path: Path) -> None:
    """A ceiling more than 40% above the reply it pins pins nothing: tighten it to the size and a margin."""
    sizes = measure(tmp_path)
    wire = sizes[name][0]
    assert wire * 1.4 >= CEILINGS[name], f"{name} is {wire} B under a ceiling of {CEILINGS[name]}: tighten it"
