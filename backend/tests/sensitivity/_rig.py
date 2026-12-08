"""A vault with a private and a restricted container, and an MCP client to ask it (entity-sensitivity).

Everything is fictional (AGENTS.md §2). Each sensitive item carries a unique ``CANARY-…``
string, so a test asserts what must not appear without knowing where it would leak from.
The vault is written through the routers in process, which is the CLI principal: writes
are not exposure, and the CLI sees everything. Reads go through ``fastmcp.Client``, which
is an MCP principal: the agent's view.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from mcp.types import TextContent, TextResourceContents

from a2kay.mcp.resources import register_entity_resources
from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import as_map, as_str, decider, dig, maps, run, untsv
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from fastmcp import FastMCP
    from fastmcp.client.transports import FastMCPTransport

    from a2kay.app import Components

#: Strings only sensitive content holds.
CANARIES = (
    "CANARY-R-BODY",
    "CANARY-R-TITLE",
    "CANARY-RC-BODY",
    "CANARY-RC-TITLE",
    "CANARY-P-BODY",
    "CANARY-P-TITLE",
    "CANARY-PC-BODY",
    "CANARY-FIELD",
    "CANARY-SRC-BODY",
)


@dataclass
class Rig:
    """The vault, its components, the refs it holds, and the server an agent meets."""

    c: Components
    refs: dict[str, str]
    server: FastMCP
    prompts: list[str] = field(default_factory=list)

    def call(self, tool: str, args: Mapping[str, object], *, answer: str | list[str] | None = None) -> Reply:
        """One tool call. ``answer``: what the owner answers an elicitation (``approve``,
        ``deny``, ``cancel``); ``None`` is a client that cannot elicit."""
        return asyncio.run(self._call(tool, args, answer))

    async def _call(self, tool: str, args: Mapping[str, object], answer: str | list[str] | None) -> Reply:
        async with self.client(answer) as client:
            result = await client.call_tool(tool, dict(args), raise_on_error=False)
        texts = [b.text for b in result.content if isinstance(b, TextContent)]
        raw = texts[0] if texts else json.dumps(result.structured_content)
        data = result.structured_content if result.structured_content is not None else untsv(json.loads(raw))
        return Reply(raw=raw, data=as_map(data), error=result.is_error)

    def client(self, answer: str | list[str] | None = None) -> Client[FastMCPTransport]:
        if answer is None:
            return Client(self.server)

        async def handler(message: str, _type: object, _params: object, _ctx: object) -> object:
            self.prompts.append(message)
            # A list answers each prompt in turn, the last one for any more.
            now = answer if isinstance(answer, str) else answer[min(len(self.prompts), len(answer)) - 1]
            if now == "approve":
                return {"value": "approve"}
            return ElicitResult(action="decline" if now == "deny" else "cancel")

        return Client(self.server, elicitation_handler=handler)

    def resource(self, uri: str) -> str:
        async def go() -> str:
            async with Client(self.server) as client:
                try:
                    contents = await client.read_resource(uri)
                except Exception as exc:  # noqa: BLE001 — a refusal is an answer too; its text is checked
                    return str(exc)
            return "".join(c.text for c in contents if isinstance(c, TextResourceContents))

        return asyncio.run(go())


@dataclass(frozen=True)
class Reply:
    raw: str
    data: dict[str, object]
    error: bool

    @property
    def code(self) -> str | None:
        return as_str(dig(self.data, "error", "code")) if self.error else None

    def rows(self, key: str) -> list[dict[str, object]]:
        """The rows under ``key`` (``items``, ``results``, ``links``); none when the reply leaves it out."""
        return maps(self.data.get(key, []))

    def at(self, *path: str | int) -> object:
        """The value at ``path`` under the reply."""
        return dig(self.data, *path)

    def leaked(self) -> list[str]:
        blob = self.raw + json.dumps(self.data, ensure_ascii=False)
        return [c for c in CANARIES if c in blob]


def build(tmp_path: Path) -> Rig:
    """The canary vault: normal, private and restricted containers, a sensitive field, links."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", sensitivity=True)
    e = c.entity_router
    refs: dict[str, str] = {}

    def make(
        key: str,
        *,
        type_: str,
        title: str,
        body: str,
        parent: str | None = None,
        fields: dict[str, object] | None = None,
    ) -> str:
        if type_ == "decision":
            fields = {**decider(e), **(fields or {})}
        ref = run(e.create(type_=type_, title=title, body=body, parent=parent, fields=fields)).ref
        refs[key] = ref
        return ref

    restricted = make(
        "restricted",
        type_="project",
        title="Wellness CANARY-R-TITLE",
        fields={"sensitivity": "restricted"},
        body="# Wellness\n\nCANARY-R-BODY lab panel notes.\n",
    )
    make("restricted_child", type_="decision", title="Dose CANARY-RC-TITLE", parent=restricted, body="CANARY-RC-BODY decided.\n")
    make("restricted_register", type_="list", title="Lab panels", parent=restricted, body="Rows.\n")
    private = make(
        "private",
        type_="project",
        title="Family CANARY-P-TITLE",
        fields={"sensitivity": "private"},
        body="# Family\n\nCANARY-P-BODY notes on the household.\n",
    )
    make("private_child", type_="decision", title="Household budget", parent=private, body="CANARY-PC-BODY decided.\n")
    source = make("source", type_="source", title="Lab report", fields={"sensitivity": "restricted"}, body="CANARY-SRC-BODY panel.\n")
    person = make("person", type_="person", title="Robin Vale", fields={"relationship": {"status": "CANARY-FIELD"}}, body="Colleague.\n")
    normal = make("normal", type_="project", title="Acme Rollout", body="# Acme\n\nThe rollout plan.\n")
    make("normal_register", type_="list", title="Acme risks", parent=normal, body="Risks.\n")
    make(
        "note",
        type_="note",
        title="Weekly review",
        body=f"Checked [[{restricted}|Wellness CANARY-R-TITLE]], [[{private}]] and [[{person}|Robin Vale]] and [[{normal}|Acme]].\n",
    )
    make("decision", type_="decision", title="Use DuckDB", parent=normal, body=f"Per the lab report [[{source}|Lab report]].\n")
    server = fastmcp_server_from_components(c)
    register_entity_resources(server, store=c.entity_store, ontology=c.ontology, graph=c.graph, intro=c.meta_router.intro, audit=c.emitter)
    return Rig(c=c, refs=refs, server=server)


__all__ = ["CANARIES", "Reply", "Rig", "build"]
