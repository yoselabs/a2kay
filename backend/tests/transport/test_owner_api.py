from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import httpx
import pytest
from a2effect import codes
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools import ToolResult
from mcp.types import CallToolRequestParams
from verbs.testing_query import assert_query_round_trip
from verbs.testing_stale304 import assert_writes_invalidate_reads

from a2kay.core.typed_errors import A2KayError
from a2kay.mcp.server import OwnerCallMiddleware, build_app, owner_api, owner_shape
from a2kay.services.history.sync.status import HistoryStatus
from tests._helpers import as_map
from tests._verbs import verbs_of

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

    from starlette.types import ASGIApp

    from a2kay.app import Components

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


contract = _load("contract", ROOT / "tools" / "contract" / "contract.py")
COMMITTED = ROOT.parent / "contract" / "openapi.json"


OPT_IN = {"level": "private", "reason": "x"}


@pytest.mark.parametrize(
    ("body", "forwarded"),
    [
        ({"ref": "project/7", "sensitive": OPT_IN}, {"ref": "project/7"}),
        ({"refs": ["project/7", {"ref": "project/8", "sensitive": OPT_IN}]}, {"refs": ["project/7", {"ref": "project/8"}]}),
        ({"queries": ["tide", {"text": "salary", "sensitive": OPT_IN}]}, {"queries": ["tide", {"text": "salary"}]}),
        ({"type": "project", "where": {"sensitive": "yes"}}, {"type": "project", "where": {"sensitive": "yes"}}),
    ],
)
def test_the_sensitive_opt_in_never_reaches_the_verb(body: dict[str, object], forwarded: dict[str, object]) -> None:
    seen: list[dict[str, object]] = []

    async def call_next(context: MiddlewareContext[CallToolRequestParams]) -> ToolResult:
        seen.append(dict(context.message.arguments or {}))
        return ToolResult(content=[], structured_content=None)

    context = MiddlewareContext(message=CallToolRequestParams(name="entity_read", arguments=body), fastmcp_context=None)
    asyncio.run(OwnerCallMiddleware().on_call_tool(context, call_next))
    assert seen == [forwarded]


@pytest.fixture(scope="module")
def vault(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Components]:
    with closing(contract._open(tmp_path_factory.mktemp("owner-api"))) as components:
        contract._fill(components)
        for name in ("Doomed", "Doomed Too", "Edited", "Edited Too"):
            asyncio.run(components.entity_router.create(type_="project", title=name, body="Doomed.\n"))
        yield components


def _version(vault: Components, ref: str) -> str:
    return asyncio.run(vault.entity_router.read(ref=ref)).meta.version


def _http(api: ASGIApp) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://a2kay.test")


async def _inner(*_: object) -> None:
    return None


def test_the_committed_document_is_what_the_api_serves(vault: Components) -> None:
    async def served() -> dict[str, object]:
        async with _http(await owner_api(vault, _inner)) as http:
            return dict((await http.get("/openapi.json")).json())

    document = asyncio.run(served())
    as_map(document["info"])["version"] = "0"
    contract._lean_openapi(document)
    assert json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n" == COMMITTED.read_text(encoding="utf-8")


def test_no_verb_that_writes_is_on_the_api(vault: Components) -> None:
    async def paths() -> set[str]:
        async with _http(await owner_api(vault, _inner)) as http:
            return set(as_map((await http.get("/openapi.json")).json()["paths"]))

    served = {p.removeprefix("/v1/") for p in asyncio.run(paths())}
    writes = {d.name for d in verbs_of(vault) if "api" in d.expose and not d.read_only}
    assert served
    assert not served & writes


def _failure(vault: Components, verb: str, arguments: dict[str, object]) -> httpx.Response:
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
    vault: Components, verb: str, arguments: dict[str, object], code: str, status: int
) -> None:
    reply = _failure(vault, verb, arguments)
    assert (reply.status_code, reply.headers["content-type"], reply.json()["code"]) == (status, "application/problem+json", code)


@pytest.mark.parametrize("verb", ["admin_health", "admin_history_status", "graph_doctor", "graph_validate_vault"])
@pytest.mark.parametrize("state", ["blocked", "failed"])
def test_diagnostics_do_not_expose_unclassified_files(vault: Components, verb: str, state: Literal["blocked", "failed"]) -> None:
    path = vault.layout.vault_root / "Stray" / "secret-dock.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text("---\ntype: note\nsensitivity: restricted\n---\nSecret dock\n")
    vault.layout.history_status_path.write_text(
        HistoryStatus(
            state=state,
            conflicted=("Stray/secret-dock.md",),
            refused=("Stray/secret-dock.md",),
            alerts=("format: secret-dock", "failed>24h"),
            last_error="fix these files before the merge can be committed: Stray/secret-dock.md",
        ).to_json()
    )
    try:
        reply = _failure(vault, verb, {})
        assert reply.status_code == 200
        assert "secret-dock" not in reply.text
    finally:
        path.unlink()
        vault.layout.history_status_path.unlink(missing_ok=True)


def test_a_stale_version_is_a_409_over_a_server_that_writes(vault: Components) -> None:
    async def ask() -> httpx.Response:
        api = await build_app(vault).api(
            auth=lambda routes: routes, etag=lambda: vault.write_scope.guard.revision, errors=codes(A2KayError)
        )
        async with _http(api) as http:
            return await http.post("/v1/entity_update", json={"ref": "project/acme-rollout", "version": "deadbeef", "title": "X"})

    reply = asyncio.run(ask())
    assert (reply.status_code, reply.json()["code"]) == (409, "version_conflict")


async def _round_trip(vault: Components) -> list[str]:
    return await assert_query_round_trip(await build_app(vault).api_server(read_only=True, shape=owner_shape))


def test_every_flat_read_round_trips_through_its_query(vault: Components) -> None:
    checked = asyncio.run(_round_trip(vault))
    assert {"entity_read", "graph_contains", "ontology_ui"} <= set(checked)


def test_no_write_leaves_a_read_answering_304(vault: Components) -> None:
    kept = {"entity_read", "entity_create", "entity_update", "entity_delete"}
    server = asyncio.run(build_app(vault).api_server(shape=lambda tool: owner_shape(tool) if tool.name in kept else None))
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
