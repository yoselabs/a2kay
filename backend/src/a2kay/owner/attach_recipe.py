from __future__ import annotations

import json

from a2kay.core.ports import DEFAULT_PORT
from a2kay.transport.endpoint import LOOPBACK, MCP_PATH


def server_name(instance: str) -> str:
    return "a2kay" if instance == "default" else f"a2kay-{instance}"


def build_attach_entry(*, instance: str = "default", host: str = LOOPBACK, port: int = DEFAULT_PORT) -> dict[str, object]:
    return {"mcpServers": {server_name(instance): {"type": "http", "url": f"http://{host}:{port}{MCP_PATH}"}}}


def mcp_json_snippet(*, instance: str = "default", host: str = LOOPBACK, port: int = DEFAULT_PORT) -> str:
    return json.dumps(build_attach_entry(instance=instance, host=host, port=port), indent=2)


__all__ = ["build_attach_entry", "mcp_json_snippet", "server_name"]
