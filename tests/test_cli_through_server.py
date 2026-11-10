"""A CLI verb runs through the server that owns the vault (cli-through-the-server).

The owner here is a real `a2kay serve` process. The CLI finds its endpoint in `cli.url`,
calls the verb there with the CLI token, and prints what the server returned: reads and
writes alike, attributed to principal `cli`, committed by the server.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport
from mcp.types import Implementation

from a2kay.cli import fast, through_server, verbs
from a2kay.core.layout import VaultLayout
from a2kay.core.owner_lock import OwnerLock
from a2kay.serve import build_agent_http_app, build_serve_server
from a2kay.services.search import embed
from a2kay.transport.endpoint import serve_mcp
from a2kay.transport.server_token import SERVER_TOKEN_HEADER, resolve_server_token
from tests._children import kill_group, spawn
from tests._cli import run_cli
from tests._helpers import run
from tests._vault import init_and_build
from tests.conftest import hermetic_env

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

#: One `a2kay serve` for the module (a child costs seconds to start): its tests run on one worker,
#: and none of them depends on what another did. Only `project/8` is ever created, by one test.
pytestmark = [pytest.mark.net, pytest.mark.xdist_group("cli-through-server")]


def _audit(config: Path, verb: str) -> list[dict[str, object]]:
    log = config / "a2kay" / "default" / "audit.jsonl"
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return [row for row in rows if row["verb"] == verb]


@dataclass(frozen=True)
class Served:
    """The served vault's folders."""

    vault: Path
    config: Path

    @property
    def flags(self) -> list[str]:
        """The CLI's global flags that name this vault."""
        return ["--vault", str(self.vault), "--config", str(self.config)]


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory, _refusing_bin: Path) -> Iterator[Served]:
    """A vault holding project "Acme Rollout" (project/7), owned by a running `a2kay serve`.

    Module-scoped, so it sets the suite's hermetic environment itself (`hermetic_env`): no test's
    own fixtures have run yet when it starts the child."""
    root = tmp_path_factory.mktemp("served")
    vault, config = root / "vault", root / "config"
    with pytest.MonkeyPatch.context() as env:
        hermetic_env(env, root / "home", _refusing_bin)
        env.setenv(embed.FAKE_MODELS_ENV, "1")
        c = init_and_build("default", vault_root=vault, config_root=config)
        run(c.entity_router.create(type_="project", id_="7", title="Acme Rollout", body="Notes.\n"))
        c.close()
        commit = ["-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "bootstrap"]
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], commit):
            subprocess.run(["git", "-C", str(vault), *args], check=True, capture_output=True)
        child_env = {**os.environ, "A2KAY_CONFIG_HOME": str(config), "A2KAY_HISTORY_REMOTE": "off"}
    child = spawn(
        [sys.executable, "-m", "a2kay", "serve"],
        cwd=vault,
        env=child_env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    url = VaultLayout.resolve("default", vault, config).cli_url_path
    try:
        deadline = time.monotonic() + 60
        while not url.exists():
            assert child.poll() is None, "the server exited"
            assert time.monotonic() < deadline, "the server never opened its CLI endpoint"
            time.sleep(0.1)
        yield Served(vault, config)
    finally:
        assert child.stdin is not None
        child.stdin.close()
        try:
            child.wait(timeout=90)  # a host under load (2026-11-10) took over 30 s to stop a server
        finally:
            kill_group(child)
    assert not url.exists(), "a stopped server leaves no cli.url"


@pytest.fixture
def served(server: Served) -> list[str]:
    """The CLI's global flags for the served vault."""
    return server.flags


def test_a_cli_write_goes_through_the_server(server: Served) -> None:
    """serve-single-owner "A CLI write goes through the server"."""
    flags = server.flags
    assert verbs.main([*flags, "entity", "create", "--type", "project", "--id", "8", "--title", "Zephyr Pilot", "--body", "Notes."]) == 0
    assert any("Zephyr Pilot" in f.read_text(encoding="utf-8") for f in server.vault.rglob("*.md"))
    log = subprocess.run(["git", "log", "--format=%B"], cwd=server.vault, capture_output=True, text=True, check=True).stdout
    assert "A2kay-Entity: kay://entity/project/8" in log
    # The first line is the fixture's own create of project/7, made in process.
    assert [row["principal"] for row in _audit(server.config, "entity.create")] == ["cli", "cli"]


def test_doctor_and_locate_read_the_graph_while_a_server_runs(served: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    """serve-single-owner "Doctor reads the graph while a server runs"."""
    verbs.main([*served, "graph", "doctor"])
    assert json.loads(capsys.readouterr().out)["summary"]

    assert verbs.main([*served, "admin", "locate", "--ref", "project/7"]) == 0
    assert "Projects/" in capsys.readouterr().out


def test_a_read_beside_a_server_leaves_no_line(server: Served) -> None:
    """audit-log "A read beside a server leaves no line": one line, by the server, as `cli`."""
    before = len(_audit(server.config, "admin.locate"))
    assert verbs.main([*server.flags, "admin", "locate", "--ref", "project/7"]) == 0
    assert [row["principal"] for row in _audit(server.config, "admin.locate")[before:]] == ["cli"]


def test_a_failed_verb_exits_as_it_would_run_here(served: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert verbs.main([*served, "entity", "read", "--ref", "project/99"]) == 2
    assert "not_found" in capsys.readouterr().err


def test_sync_goes_through_the_server(served: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert verbs.main([*served, "admin", "sync"]) == 0
    assert "state" in json.loads(capsys.readouterr().out)


def test_a_cli_newer_than_the_server_refuses(
    served: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(through_server, "build_identity", lambda: "0.1.0+999999.gabcdef0")
    assert verbs.main([*served, "admin", "locate", "--ref", "project/7"]) == 1
    assert "Restart the a2kay server" in capsys.readouterr().err


def test_a_server_that_has_not_opened_its_endpoint_says_retry(tmp_path: Path) -> None:
    c = init_and_build("default", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    layout = c.layout
    c.close()
    lock = OwnerLock.acquire(layout.owner_lock, vault=layout.vault_root)
    try:
        with pytest.raises(through_server.ServerStartingError, match="retry"):
            asyncio.run(through_server.call_server(layout, "admin_locate", {"ref": "project/7"}, wait=0.3))
    finally:
        lock.release()


def test_an_agent_cannot_claim_the_cli_principal(tmp_path: Path) -> None:
    """serve-single-owner "An agent cannot claim the CLI principal"."""
    c = init_and_build("default", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = resolve_server_token(c.layout)
    server = build_serve_server(c, transport="http", enable_spoke=False)

    async def scenario() -> None:
        async with serve_mcp(build_agent_http_app(server, token)) as url:
            transport = StreamableHttpTransport(url, headers={SERVER_TOKEN_HEADER: token})
            async with Client(transport, client_info=Implementation(name="a2kay-cli", version="1")) as client:
                made = await client.call_tool("create", {"type": "project", "body": "Notes.\n", "id": "9", "title": "Orion"})
                assert not made.is_error

    asyncio.run(scenario())
    assert [e.principal for e in c.audit.query(verb="entity.create")] == ["mcp:a2kay-cli"]


@pytest.fixture
def table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """This build's verb table in a cache folder of its own, written by one full CLI parse."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    verbs._build_parser()


@pytest.mark.usefixtures("table")
def test_a_read_beside_a_server_loads_neither_the_app_nor_the_mcp_stack(served: list[str], tmp_path: Path) -> None:
    """serve-single-owner "A fast read beside a server": the child imports no app, no router, no MCP SDK."""
    probe = (
        "import sys, json\n"
        "from a2kay.__main__ import main\n"
        "try:\n"
        "    main(sys.argv[1:])\n"
        "except SystemExit as exc:\n"
        "    code = exc.code\n"
        "loaded = [m for m in ('a2kay.app', 'a2kay.routers', 'fastmcp', 'mcp') if m in sys.modules]\n"
        "print(json.dumps(loaded), file=sys.stderr)\n"
    )
    env = {**os.environ, "XDG_CACHE_HOME": str(tmp_path / "cache")}
    done = subprocess.run(
        [sys.executable, "-c", probe, *served, "admin", "locate", "--ref", "project/7"], env=env, capture_output=True, text=True, check=True
    )
    assert "Projects/" in done.stdout
    assert json.loads(done.stderr.splitlines()[-1]) == []


@pytest.mark.usefixtures("table")
def test_a_fast_read_prints_and_exits_as_the_full_path_does(served: list[str]) -> None:
    ok = run_cli(*served, "admin", "locate", "--ref", "project/7")
    assert (ok.returncode, "Projects/" in ok.stdout) == (0, True)
    missing = run_cli(*served, "entity", "read", "--ref", "project/99")
    assert missing.returncode == 2
    assert "not_found" in missing.stderr


@pytest.mark.usefixtures("table")
def test_a_newer_cli_refuses_on_the_fast_path_too(served: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fast, "build_identity", lambda: "0.1.0+999999.gabcdef0")
    refused = run_cli(*served, "admin", "locate", "--ref", "project/7")
    assert refused.returncode == 1
    assert "Restart the a2kay server" in refused.stderr


@pytest.mark.usefixtures("table")
def test_a_cli_url_left_by_a_stopped_server_runs_the_verb_here(tmp_path: Path) -> None:
    """serve-single-owner "A stale endpoint file is passed over"."""
    c = init_and_build("default", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    run(c.entity_router.create(type_="project", id_="7", title="Acme Rollout", body="Notes.\n"))
    layout = c.layout
    c.close()
    layout.cli_url_path.write_text("http://127.0.0.1:9/mcp/", encoding="utf-8")
    ran = run_cli("--vault", str(layout.vault_root), "--config", str(tmp_path / "config"), "admin", "locate", "--ref", "project/7")
    assert (ran.returncode, "Projects/" in ran.stdout) == (0, True)


@pytest.mark.usefixtures("table")
@pytest.mark.parametrize(
    "words",
    [
        ["find", "type=project", "limit=1"],
        ["graph", "find", "--type", "project,research", "--limit=1"],
        ["intro", 'kinds=["project"]', "purpose=write"],
        ["entity", "create", "--type", "project", "--title", "Dock", "--body", "Pier.", "candidates=false"],
    ],
)
def test_the_fast_path_reads_the_spellings_a_tool_call_is_written_in(served: list[str], words: list[str]) -> None:
    ran = run_cli(*served, *words)
    assert ran.returncode == 0, ran.stderr
