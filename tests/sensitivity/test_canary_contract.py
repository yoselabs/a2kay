"""No tool and no resource surfaces a canary without an opt-in (entity-sensitivity §5.8).

Every tool the server lists must have a call here, so a tool added later fails this test
until someone says how to call it — then it is covered. Each call is made as an agent
(an MCP principal) against the canary vault in ``_rig``, including calls that fail on
purpose: an error payload is a response too.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from fastmcp import Client

from tests.sensitivity._rig import build

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from tests.sensitivity._rig import Rig


def _calls(rig: Rig) -> dict[str, list[dict[str, Any]]]:
    r = rig.refs
    return {
        "intro": [{}, {"view": "stats"}, {"kinds": ["project"]}],
        "find": [
            {"type": "project"},
            {"type": "decision", "counts": ["status"]},
            {"backlinks_of": r["person"]},
            {"outgoing_of": r["note"]},
            {"outgoing_of": r["decision"]},
            {"parent": "/"},
            {"order": "-when", "limit": 50},
            {"parent": r["restricted"]},
            {"backlinks_of": r["source"]},
            # A field declared sensitive is no filter or facet: either would confirm or list values.
            {"type": "person", "where": {"relationship.status": "x"}},
            {"type": "person", "counts": ["relationship"]},
            {"type": "person", "counts": ["tags"]},
        ],
        "read": [
            {"ref": r["note"]},
            {"ref": r["decision"]},
            {"ref": r["person"]},
            {"ref": r["normal"]},
            {"ref": r["restricted"]},
            {"ref": r["private_child"]},
            {"ref": "Lab panels"},
        ],
        "attachment": [{"ref": r["restricted"]}, {"ref": r["source"], "format": "link"}],
        "create": [
            {"type": "decision", "body": "Notes.\n", "title": "Follow-up", "parent": r["restricted"], "fields": {"decided_by": r["person"]}}
        ],
        "update": [
            {"ref": r["restricted_child"], "version": "stale", "body": "edit"},
            {"ref": r["private"], "version": "stale", "fields": {"tags": ["x"]}},
        ],
        "delete": [{"ref": r["restricted"]}],
        "feedback": [{"situation": "reading", "friction": "none"}],
    }


_RESOURCES: list[Callable[[Rig], str]] = [
    lambda _r: "kay://entity",
    lambda _r: "kay://intro",
    lambda _r: "kay://entity/project",
    lambda _r: "kay://entity/decision",
    lambda _r: "kay://entity/list",
    lambda _r: "kay://entity/source",
    lambda r: f"kay://entity/{r.refs['restricted']}",
    lambda r: f"kay://entity/{r.refs['person']}",
    lambda r: f"kay://entity/{r.refs['note']}",
]


def _tool_names(rig: Rig) -> set[str]:
    async def go() -> set[str]:
        async with Client(rig.server) as client:
            return {t.name for t in await client.list_tools()}

    return asyncio.run(go())


def test_every_tool_has_a_canary_call(tmp_path: Path) -> None:
    rig = build(tmp_path)
    assert _tool_names(rig) <= set(_calls(rig)), "a tool has no canary call: add one here"


def test_no_tool_or_resource_leaks_a_canary(tmp_path: Path) -> None:
    rig = build(tmp_path)
    leaks: list[str] = []
    for tool, arg_sets in _calls(rig).items():
        for args in arg_sets:
            reply = rig.call(tool, args)
            leaks.extend(f"{tool}({args}): {c}" for c in reply.leaked())
    for uri_of in _RESOURCES:
        uri = uri_of(rig)
        text = rig.resource(uri)
        leaks.extend(f"{uri}: {c}" for c in ("CANARY",) if c in text)
    assert leaks == []
