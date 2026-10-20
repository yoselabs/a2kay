"""The server as a whole (STEPS.md): served over HTTP as a child process or from this
process, sessions that connect to it by name, and the in-process server stopping and starting."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import TYPE_CHECKING, Any

import httpx
from fastmcp import Client
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport
from mcp.types import Implementation
from pytest_bdd import given, parsers, when

from a2kay.core.layout import VaultLayout
from a2kay.serve import HttpServer
from a2kay.transport.readiness import Readiness
from a2kay.transport.server_token import SERVER_TOKEN_HEADER, resolve_server_token
from a2kay.transport.stage_log import log_stages
from tests._children import kill_group, spawn

if TYPE_CHECKING:
    from a2kay.transport.readiness import Event, Stage
    from tests.usecases.conftest import Agent

#: How long a child server may take to answer (the import alone is seconds under load).
_START_TIMEOUT = 90.0


def _url(agent: Agent) -> str:
    return f"http://127.0.0.1:{agent.port}/mcp/"


def _token(agent: Agent) -> str:
    from tests.usecases.conftest import INSTANCE  # noqa: PLC0415 — conftest imports this module

    return resolve_server_token(VaultLayout.resolve(INSTANCE, agent.vault))


def _http_client(agent: Agent, name: str) -> Client[Any]:
    transport = StreamableHttpTransport(_url(agent), headers={SERVER_TOKEN_HEADER: _token(agent)})
    return Client(transport, client_info=Implementation(name=name, version="1"))


@given("the vault is served over HTTP")
def _served_over_http(agent: Agent) -> None:
    # `a2kay serve` as the owner starts it: its own process, owning the vault.
    assert agent.components is None, "this process already owns the vault"
    log = (agent.root / "serve.log").open("w")
    child = spawn(
        [sys.executable, "-m", "a2kay", "serve", "--transport", "http", "--port", str(agent.port)],
        cwd=agent.workdir,
        env=dict(os.environ),
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
    )

    def stop() -> None:
        kill_group(child)
        log.close()

    agent.cleanups.append(stop)
    agent.extra["server log"] = lambda: (agent.root / "serve.log").read_text(encoding="utf-8")
    deadline = time.monotonic() + _START_TIMEOUT
    # Started is what its /healthz says: ready.
    while not _ready(agent):
        assert child.poll() is None, (agent.root / "serve.log").read_text()
        assert time.monotonic() < deadline, f"the server was not ready within {_START_TIMEOUT}s"
        time.sleep(0.05)
    # Sessions nobody named reach it over HTTP too, as the observer.
    agent.extra["connect"] = lambda actor: _http_client(agent, actor.replace(" ", "-"))


def _ready(agent: Agent) -> bool:
    """Whether the server on `$PORT` says on /healthz that it is ready."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{agent.port}/healthz", timeout=5):
            return True
    except OSError:
        return False  # not listening yet, or it answers 503 and waits for a stage


@given(parsers.re(r'the vault is served over HTTP from this process(?:, paused at its "(?P<pause>[^"]+)" stage)?$'))
def _served_from_this_process(agent: Agent, pause: str | None) -> None:
    # What `a2kay serve --transport http` runs, on a thread; its startup log goes to serve.log.
    assert agent.components is None, "this process already owns the vault"
    from tests.usecases.conftest import INSTANCE  # noqa: PLC0415 — conftest imports this module

    readiness = Readiness()
    log = (agent.root / "serve.log").open("w", encoding="utf-8")
    undo_log = log_stages(readiness, log)
    settled, held, resume = threading.Event(), threading.Event(), threading.Event()

    def watch(event: Event, stage: Stage) -> None:
        if event in ("ready", "refused"):
            settled.set()
        # Held at the stage's first progress, so /healthz has a count to name; on the
        # stage's own thread, so nothing else of it runs meanwhile.
        if event == "progress" and stage.name == pause and not held.is_set():
            held.set()
            _ = resume.wait(_START_TIMEOUT)

    unsubscribe = readiness.subscribe(watch)
    server = HttpServer(INSTANCE, readiness=readiness, port=agent.port, vault_root=agent.vault)
    failed: list[BaseException] = []

    def run() -> None:
        try:
            server.run()
        except BaseException as exc:  # noqa: BLE001 — reported by the step that waits on it
            failed.append(exc)
        finally:
            settled.set()

    thread = threading.Thread(target=run, name="a2kay-serve", daemon=True)
    thread.start()

    def stop() -> None:
        resume.set()
        server.stop()
        thread.join(_START_TIMEOUT)
        unsubscribe()
        undo_log()
        log.close()

    agent.cleanups.append(stop)
    reached = held if pause is not None else settled
    assert reached.wait(_START_TIMEOUT), f"the server did not reach {pause or 'ready'} within {_START_TIMEOUT}s"
    assert not failed, f"the server did not start: {failed[0]!r}"
    agent.extra["resume"] = (resume, settled)


@when("the server resumes")
def _server_resumes(agent: Agent) -> None:
    # The held stage goes on; the step returns once the server has finished starting.
    resume, settled = agent.extra["resume"]
    resume.set()
    assert settled.wait(_START_TIMEOUT), f"the server did not finish starting within {_START_TIMEOUT}s"


_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "caller", "version": "1"}},
}


@when(parsers.re(r'a caller reaches the server with (?P<credential>the token|no token)(?: as host "(?P<host>[^"]+)")?'))
def _reach_server(agent: Agent, credential: str, host: str | None) -> None:
    headers = {"accept": "application/json, text/event-stream"}
    if credential == "the token":
        headers[SERVER_TOKEN_HEADER] = _token(agent)
    if host is not None:
        headers["host"] = agent.substitute(host)
    agent.extra["server status"] = httpx.post(_url(agent), json=_INITIALIZE, headers=headers).status_code


@given(parsers.re(r'(?P<actor>the agent|someone else) connects as client "(?P<client>[^"]+)" through "(?P<route>[^"]+)"'))
@when(parsers.re(r'(?P<actor>the agent|someone else) connects as client "(?P<client>[^"]+)" through "(?P<route>[^"]+)"'))
def _connects(agent: Agent, actor: str, client: str, route: str) -> None:
    assert actor not in agent.sessions, f"{actor} is already connected"
    if route == "http":
        session = _http_client(agent, client)
    else:
        argv = shlex.split(agent.substitute(route))
        assert argv[0] == "a2kay", f"a client starts only a2kay: {route}"
        transport = StdioTransport(sys.executable, ["-m", "a2kay", *argv[1:]], env=dict(os.environ), cwd=str(agent.workdir))
        session = Client(transport, client_info=Implementation(name=client, version="1"))
    agent.runner.run(session.__aenter__())
    agent.sessions[actor] = session


@when(parsers.re(r"the server (?P<event>stops|starts)$"))
def _server_event(agent: Agent, event: str) -> None:
    if event == "stops":
        agent.stop()
    else:
        assert agent.components is None, "the server is already running"
        agent.session()
