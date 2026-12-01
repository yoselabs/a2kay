"""tools/openapi: the experiment's OpenAPI document and Starlette adapter over three verbs (a2kay-m41t)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import jsonschema
import pytest

from a2kay.mcp.server import _descriptors_for, fastmcp_server_from_components, owner_api

if TYPE_CHECKING:
    from types import ModuleType

    from a2kay.app import Components

ROOT = Path(__file__).resolve().parents[3]  # backend/
TOOLS = ROOT / "tools"
COMMITTED = ROOT.parent / "frontend" / "gen" / "openapi.json"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


contract = _load("contract", TOOLS / "contract" / "contract.py")
sys.path.insert(0, str(TOOLS / "openapi"))
emit = _load("emit", TOOLS / "openapi" / "emit.py")
adapter = _load("adapter", TOOLS / "openapi" / "adapter.py")


@pytest.fixture(scope="module")
def vault(tmp_path_factory: pytest.TempPathFactory) -> Components:
    components: Components = contract._open(tmp_path_factory.mktemp("openapi"))
    contract._fill(components)
    return components


@pytest.fixture(scope="module")
def app(vault: Components) -> Any:
    return adapter.build_app(vault)


class Client:
    """The adapter over its ASGI interface, in process: ``post`` is one call on a fresh event loop."""

    def __init__(self, app: Any) -> None:
        self._app = app

    def post(self, path: str, json: dict[str, Any]) -> httpx.Response:
        async def send() -> httpx.Response:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self._app), base_url="http://a2kay.test") as http:
                return await http.post(path, json=json)

        return asyncio.run(send())


@pytest.fixture(scope="module")
def client(app: Any) -> Client:
    return Client(app)


def test_the_committed_document_is_what_the_registry_emits(vault: Components) -> None:
    assert emit.dumps(emit.build_spec(_descriptors_for(vault, "api"))) == COMMITTED.read_text(encoding="utf-8")


def test_a_verb_with_overloads_is_one_operation_per_overload(vault: Components) -> None:
    paths = emit.build_spec(_descriptors_for(vault, "api"))["paths"]
    assert sorted(paths) == [
        f"/api/{n}"
        for n in ("entity_read", "entity_read_batch", "entity_update", "entity_update_batch", "graph_query", "graph_query_batch")
    ]
    single = paths["/api/entity_read"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert single == {"$ref": "#/components/schemas/EntityRead"}  # not `EntityRead | ReadBatchResult`


#: Each failure path of the three verbs: the same code over the agent surface (MCP) and over HTTP, and the status HTTP gives it.
FAILURES = [
    ("entity_update", "update", {"ref": "project/acme-rollout", "version": "deadbeef", "title": "X"}, "version_conflict", 409),
    ("entity_update", "update", {"ref": "project/acme-rollout", "title": "X"}, "invalid_argument", 400),
    ("entity_update", "update", {"ref": "project/nope", "version": "aa", "title": "X"}, "not_found", 404),
    ("entity_update", "update", {"ref": "project/acme-rollout", "version": "aa", "bogus": 1}, "unknown_argument", 400),
    ("entity_read", "read", {"ref": "project/nope"}, "not_found", 404),
    ("graph_query", "find", {"type": "nokind"}, "unknown_type", 400),
    ("graph_query", "find", {"limit": "many"}, "invalid_argument", 400),
]


@pytest.mark.parametrize("failure", FAILURES)
def test_a_failure_has_the_same_code_over_mcp_and_http(
    vault: Components, client: Client, failure: tuple[str, str, dict[str, Any], str, int]
) -> None:
    operation, tool, arguments, code, status = failure
    mcp = fastmcp_server_from_components(vault)
    refused = asyncio.run(mcp.call_tool(tool, arguments))
    assert refused.is_error
    assert (refused.structured_content or {})["error"]["code"] == code
    reply = client.post(f"/api/{operation}", json=arguments)
    assert reply.status_code == status
    assert reply.headers["content-type"] == "application/problem+json"
    assert reply.json()["code"] == code


@pytest.mark.parametrize(
    ("operation", "arguments"),
    [("entity_read", {"ref": "project/acme-rollout", "section": "*"}), ("graph_query", {"type": "project", "limit": 25})],
)
def test_a_read_is_byte_for_byte_what_the_owner_api_answers(
    vault: Components, client: Client, operation: str, arguments: dict[str, Any]
) -> None:
    call, _ = owner_api(vault)

    async def ask() -> tuple[bool, Any]:
        return await call(operation, arguments)

    failed, expected = asyncio.run(ask())
    assert not failed
    assert client.post(f"/api/{operation}", json=arguments).json() == expected


def test_a_sample_reply_validates_against_the_emitted_schema(vault: Components, client: Client) -> None:
    spec = json.loads(COMMITTED.read_text(encoding="utf-8"))
    for operation, arguments in (
        ("entity_read", {"ref": "project/acme-rollout", "section": "*"}),
        ("graph_query", {"type": "project", "limit": 25}),
    ):
        schema = spec["paths"][f"/api/{operation}"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
        jsonschema.validate(client.post(f"/api/{operation}", json=arguments).json(), {**schema, "components": spec["components"]})
