"""The owner API's router and the verbs behind it: mcp-http's routes over a2kay's read verbs (ADR 0078, shelf ADR 0037).
What the owner's browser sees over a served vault is the use-case feature `read_the_vault_over_the_owner_api.feature`; here
are the router, the one argument the API drops, and the shelf's own guards run against a2kay's real verbs."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import mcp_http
import pytest
from a2effect import codes
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools import ToolResult
from mcp.types import CallToolRequestParams
from mcp_http.testing_query import assert_query_round_trip
from mcp_http.testing_stale304 import assert_writes_invalidate_reads

from a2kay.core.typed_errors import A2KayError
from a2kay.mcp.server import OwnerCallMiddleware, _descriptors_for, owner_api, owner_server
from a2kay.transport.owner_api import OwnerApi

if TYPE_CHECKING:
    from collections.abc import MutableMapping

    from a2kay.app import Components

ROOT = Path(__file__).resolve().parents[2]  # backend/


def _load(name: str, path: Path) -> Any:  # Any: a script loaded by path
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


contract = _load("contract", ROOT / "tools" / "contract" / "contract.py")
COMMITTED = ROOT.parent / "contract" / "openapi.json"


# --- the router ------------------------------------------------------------------------------------------------------


async def _answers(label: str) -> Any:
    async def app(scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": label.encode()})

    return app


def _ask(path: str) -> bytes:
    async def go() -> bytes:
        api = OwnerApi(
            await _answers("inner"),
            await _answers("vault"),
            await _answers("live"),
            spec=b'{"openapi": "3.1.0"}',
            live_verbs=["admin_health"],
        )
        sent: list[MutableMapping[str, Any]] = []

        async def receive() -> MutableMapping[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: MutableMapping[str, Any]) -> None:
            sent.append(message)

        await api({"type": "http", "path": path, "method": "GET"}, receive, send)
        return bytes(sent[1]["body"])

    return asyncio.run(go())


@pytest.mark.parametrize(
    ("path", "answer"),
    [
        ("/v1/entity_read", b"vault"),
        ("/v1/admin_health", b"live"),
        ("/v1/admin_health_extra", b"vault"),
        ("/openapi.json", b'{"openapi": "3.1.0"}'),
        ("/mcp/", b"inner"),
        ("/ui/", b"inner"),
    ],
)
def test_the_router_sends_each_path_to_the_app_that_answers_it(path: str, answer: bytes) -> None:
    assert _ask(path) == answer


# --- the one argument the API drops ----------------------------------------------------------------------------------

OPT_IN = {"level": "private", "reason": "x"}


@pytest.mark.parametrize(
    ("body", "forwarded"),
    [
        ({"ref": "project/7", "sensitive": OPT_IN}, {"ref": "project/7"}),
        ({"refs": ["project/7", {"ref": "project/8", "sensitive": OPT_IN}]}, {"refs": ["project/7", {"ref": "project/8"}]}),
        ({"queries": ["tide", {"text": "salary", "sensitive": OPT_IN}]}, {"queries": ["tide", {"text": "salary"}]}),
        # A field named `sensitive` in a filter is the owner's own query, not the opt-in.
        ({"type": "project", "where": {"sensitive": "yes"}}, {"type": "project", "where": {"sensitive": "yes"}}),
    ],
)
def test_the_sensitive_opt_in_never_reaches_the_verb(body: dict[str, Any], forwarded: dict[str, Any]) -> None:
    """The owner API reads at normal visibility (a2kay-qh19, review F3): consent grants `private` with no prompt, so an
    opt-in a page sends must not get through."""
    seen: list[dict[str, Any]] = []

    async def call_next(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        seen.append(dict(context.message.arguments or {}))
        return ToolResult(content=[], structured_content=None)

    context = MiddlewareContext(message=CallToolRequestParams(name="entity_read", arguments=body), fastmcp_context=None)
    asyncio.run(OwnerCallMiddleware().on_call_tool(context, call_next))
    assert seen == [forwarded]


# --- a2kay's real verbs under the shelf's guards ---------------------------------------------------------------------


@pytest.fixture(scope="module")
def vault(tmp_path_factory: pytest.TempPathFactory) -> Components:
    components: Components = contract._open(tmp_path_factory.mktemp("owner-api"))
    contract._fill(components)
    for name in ("Doomed", "Doomed Too", "Edited", "Edited Too"):
        asyncio.run(components.entity_router.create(type_="project", title=name, body="Doomed.\n"))
    return components


def _version(vault: Components, ref: str) -> str:
    return asyncio.run(vault.entity_router.read(ref=ref)).meta.version


def _http(api: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://a2kay.test")


async def _inner(*_: Any) -> None:
    return None


def test_the_committed_document_is_what_the_api_serves(vault: Components) -> None:
    async def served() -> dict[str, Any]:
        async with _http(await owner_api(vault, _inner)) as http:
            return dict((await http.get("/openapi.json")).json())

    document = asyncio.run(served())
    document["info"]["version"] = "0"  # the running build's own, which the committed copy leaves out
    assert json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n" == COMMITTED.read_text(encoding="utf-8")


def test_no_verb_that_writes_is_on_the_api(vault: Components) -> None:
    async def paths() -> set[str]:
        async with _http(await owner_api(vault, _inner)) as http:
            return set((await http.get("/openapi.json")).json()["paths"])

    served = {p.removeprefix("/v1/") for p in asyncio.run(paths())}
    writes = {d.name for d in _descriptors_for(vault, "api") if not d.hints.read_only}
    assert served
    assert not served & writes


def _failure(vault: Components, verb: str, arguments: dict[str, Any]) -> httpx.Response:
    async def ask() -> httpx.Response:
        async with _http(await owner_api(vault, _inner)) as http:
            return await http.post(f"/v1/{verb}", json=arguments)

    return asyncio.run(ask())


@pytest.mark.parametrize(
    ("verb", "arguments", "code", "status"),
    [
        ("entity_read", {"ref": "project/nope"}, "not_found", 404),
        ("graph_query", {"type": "nokind"}, "unknown_type", 400),
        ("graph_query", {"limit": "many"}, "invalid_argument", 400),
        ("entity_read", {"ref": "project/acme-rollout", "bogus": 1}, "unknown_argument", 400),
    ],
)
def test_a_failure_is_a_problem_with_the_status_its_error_declares(
    vault: Components, verb: str, arguments: dict[str, Any], code: str, status: int
) -> None:
    reply = _failure(vault, verb, arguments)
    assert (reply.status_code, reply.headers["content-type"], reply.json()["code"]) == (status, "application/problem+json", code)


def test_a_stale_version_is_a_409_over_a_server_that_writes(vault: Components) -> None:
    async def ask() -> httpx.Response:
        async with _http(await mcp_http.mount(owner_server(_descriptors_for(vault, "api")), errors=codes(A2KayError))) as http:
            return await http.post("/v1/entity_update", json={"ref": "project/acme-rollout", "version": "deadbeef", "title": "X"})

    reply = asyncio.run(ask())
    assert (reply.status_code, reply.json()["code"]) == (409, "version_conflict")


def test_every_flat_read_round_trips_through_its_query(vault: Components) -> None:
    reads = [d for d in _descriptors_for(vault, "api") if d.hints.read_only]
    checked = asyncio.run(assert_query_round_trip(owner_server(reads)))
    assert {"entity_read", "graph_contains", "ontology_ui"} <= set(checked)


def test_no_write_leaves_a_read_answering_304(vault: Components) -> None:
    """The writes of the agent surface (create, update, delete, each with its batch form) against a read of the vault. The
    other write verbs are the job spoke's and the feedback list's, which a read of the vault does not show."""
    server = owner_server(
        [d for d in _descriptors_for(vault, "api") if d.name in {"entity_read", "entity_create", "entity_update", "entity_delete"}]
    )
    samples = {
        "entity_create": {"type": "project", "title": "Fresh", "body": "Fresh.\n"},
        "entity_create_2": {"items": [{"type": "project", "title": "Fresh Too", "body": "Fresh too.\n"}]},
        "entity_update": {"ref": "project/edited", "version": _version(vault, "project/edited"), "title": "Edited Again"},
        "entity_update_2": {"items": [{"ref": "project/edited-too", "version": _version(vault, "project/edited-too"), "title": "Again"}]},
        "entity_delete": {"ref": "project/doomed", "version": _version(vault, "project/doomed")},
        "entity_delete_2": {"items": [{"ref": "project/doomed-too", "version": _version(vault, "project/doomed-too")}]},
    }
    asyncio.run(
        assert_writes_invalidate_reads(
            server, etag=lambda: vault.write_scope.guard.revision, reads={"entity_read": {"ref": "project/acme-rollout"}}, writes=samples
        )
    )
