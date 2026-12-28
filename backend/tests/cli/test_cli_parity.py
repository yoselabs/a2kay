from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

import httpx
from fastmcp import Client

from a2kay.cli.render import KIND_EXIT
from a2kay.core.typed_errors import NotFoundError, ValidationFailedError, VersionConflictError
from a2kay.mcp.server import agent_name, build_app, fastmcp_server_from_components, owner_api, owner_shape
from a2kay.verb_surface import grammar
from a2kay.verb_surface import table as verb_table
from tests._cli import run_cli
from tests._vault import init_and_build
from tests._verbs import Verb, verbs_of

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from verb_cli import FlagSpec

    from a2kay.app import Components

_EXPECTED: dict[str, set[str]] = {
    "ontology": {"list_types", "ui", "describe", "register", "update", "delete_type", "validate_type"},
    "entity": {"read", "create", "update", "delete", "write_distilled", "attachment"},
    "graph": {"query", "backlinks", "broken_refs", "contains", "contained_in", "walk", "validate_vault", "mention_clusters", "pending"},
    "admin": {"health", "instance_info", "reindex", "reconcile", "audit_log", "profile_get", "profile_set", "export_vault"},
    "meta": {"intro", "suggest_profile", "feedback"},
}


def _components(tmp_path: Path) -> Components:
    return init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _registry(tmp_path: Path) -> list[tuple[str, Verb]]:
    c = _components(tmp_path)
    return [(d.group or "", d) for d in verbs_of(c)]


def test_every_expected_verb_is_registered(tmp_path: Path) -> None:
    by_router: dict[str, set[str]] = {}
    for slug, d in _registry(tmp_path):
        by_router.setdefault(slug, set()).add(d.name.removeprefix(f"{slug}_"))
    for slug, names in _EXPECTED.items():
        assert names <= by_router.get(slug, set()), f"{slug} missing {names - by_router.get(slug, set())}"


def test_removed_verbs_are_gone(tmp_path: Path) -> None:
    names = {d.name for _, d in _registry(tmp_path)}
    assert not any(n.endswith("exists") for n in names)
    assert not any(n.endswith("next_id") for n in names)


def test_admin_verbs_are_cli_only(tmp_path: Path) -> None:
    owner_reads = {"admin_health", "admin_history_status", "admin_instance_info", "admin_list_jobs", "admin_job_status", "admin_problems"}
    for slug, d in _registry(tmp_path):
        if slug == "admin":
            want = ("api",) if d.name in owner_reads else ()
            assert d.expose == want, f"{d.name} should expose {want}, got {d.expose}"


def test_reconcile_is_cli_only(tmp_path: Path) -> None:
    reconcile = next(d for _, d in _registry(tmp_path) if d.name == "admin_reconcile")
    assert reconcile.expose == (), f"reconcile should be CLI-only, got {reconcile.expose}"


def test_frozen_data_verbs_are_on_mcp(tmp_path: Path) -> None:
    frozen = {
        "entity_read",
        "entity_create",
        "entity_update",
        "entity_delete",
        "entity_attachment",
        "graph_query",
        "meta_intro",
        "meta_feedback",
    }
    on_mcp = {d.name for _, d in _registry(tmp_path) if "mcp" in d.expose}
    assert frozen <= on_mcp, f"frozen data verbs missing from MCP: {frozen - on_mcp}"


def test_canonical_names_are_globally_unique(tmp_path: Path) -> None:
    names = [d.name for _, d in _registry(tmp_path)]
    dupes = {n for n in names if names.count(n) > 1}
    assert not dupes, f"canonical-name collision: {dupes}"


def test_typed_errors_carry_a2effect_kind() -> None:
    assert NotFoundError.kind == "input"
    assert ValidationFailedError.kind == "input"
    assert VersionConflictError.kind == "policy"


def test_the_cached_verb_table_equals_a_fresh_walk_of_the_routers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    asyncio.run(grammar.write_verb_table())
    dispatch, _ = asyncio.run(grammar.table())
    assert dispatch
    for (slug, leaf), fresh in dispatch.items():
        cached = verb_table.specs_for(slug, leaf)
        assert cached is not None, f"{slug} {leaf} is missing from the table"
        assert [_shape(s) for s in cached] == [_shape(s) for s in fresh], f"{slug} {leaf}"


def _shape(spec: FlagSpec) -> tuple[object, ...]:
    base = "json" if spec.needs_json else spec.base
    return (spec.dest, spec.flag, base, spec.required, spec.default, spec.help)


_HINTS = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")


def _hints(annotations: object) -> tuple[object, ...]:
    return tuple(getattr(annotations, name, None) for name in _HINTS)


def test_the_three_surfaces_list_the_same_verbs_with_the_same_hints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    c = _components(tmp_path)
    app = build_app(c)
    registry = {agent_name(t): t for t in app.build_tools(surface="mcp")}

    async def listings() -> tuple[dict[str, tuple[object, ...]], dict[str, tuple[object, ...]], set[tuple[str, str]]]:
        async with Client(fastmcp_server_from_components(c)) as client:
            mcp = {t.name: _hints(t.annotations) for t in await client.list_tools()}
        api_server = await app.api_server(read_only=True, shape=owner_shape)
        api = {t.name: _hints(t.annotations) for t in await api_server.list_tools()}
        dispatch, _ = await grammar.table()
        return mcp, api, set(dispatch)

    mcp, api, cli = asyncio.run(listings())
    assert mcp
    for name, hints in mcp.items():
        slug, _, leaf = registry[name].name.partition("_")
        assert (slug, leaf) in cli, f"{name} is on MCP but not on the CLI"
        assert hints == _hints(registry[name].annotations), name
    read_only = {registry[name].name for name, hints in mcp.items() if hints[0]}
    assert read_only <= set(api), "an MCP read the owner's API does not offer"
    assert all(
        api[registry_name] == _hints(next(t for t in registry.values() if t.name == registry_name).annotations)
        for registry_name in read_only
    )
    assert not {registry[name].name for name, hints in mcp.items() if not hints[0]} & set(api), "a write is on the read-only API"


def test_one_refusal_has_one_code_on_mcp_api_and_cli(tmp_path: Path) -> None:
    c = _components(tmp_path)

    async def over_mcp_and_api() -> tuple[str, str]:
        async with Client(fastmcp_server_from_components(c)) as client:
            res = await client.call_tool("read", {"ref": "project/nope"}, raise_on_error=False)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=await owner_api(c, _nothing)), base_url="http://a2kay.test") as http:
            reply = await http.post("/v1/entity_read", json={"ref": "project/nope"})
        assert res.structured_content is not None
        return res.structured_content["error"]["code"], json.loads(reply.text)["code"]

    mcp_code, api_code = asyncio.run(over_mcp_and_api())
    c.close()
    cli = run_cli(
        "entity",
        "read",
        "--ref",
        "project/nope",
        "--vault",
        str(tmp_path / "vault"),
        "--config",
        str(tmp_path / "config"),
        "--instance",
        "kay-test",
    )
    assert mcp_code == api_code == "not_found"
    assert f"({mcp_code})" in cli.stderr
    assert cli.returncode == KIND_EXIT[NotFoundError.kind]


async def _nothing(*_: object) -> None:
    return None
