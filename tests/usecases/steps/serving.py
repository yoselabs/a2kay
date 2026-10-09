"""The server as a whole (STEPS.md): served over HTTP as a child process, sessions that
connect to it by name, and the in-process server stopping and starting."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import time
from typing import TYPE_CHECKING, Any

from fastmcp import Client
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport
from mcp.types import Implementation
from pytest_bdd import given, parsers, when

from a2kay.core.layout import VaultLayout
from a2kay.owner.bridge import answers
from a2kay.transport.server_token import SERVER_TOKEN_HEADER, resolve_server_token

if TYPE_CHECKING:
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
    child = subprocess.Popen(
        [sys.executable, "-m", "a2kay", "serve", "--transport", "http", "--port", str(agent.port)],
        cwd=agent.vault,
        env=dict(os.environ),
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
    )

    def stop() -> None:
        child.terminate()
        try:
            child.wait(10)
        except subprocess.TimeoutExpired:
            child.kill()
        log.close()

    agent.cleanups.append(stop)
    deadline = time.monotonic() + _START_TIMEOUT
    while not answers(_url(agent), _token(agent)):
        assert child.poll() is None, (agent.root / "serve.log").read_text()
        assert time.monotonic() < deadline, f"the server did not answer within {_START_TIMEOUT}s"
        time.sleep(0.2)
    # Sessions nobody named reach it over HTTP too, as the observer.
    agent.extra["connect"] = lambda actor: _http_client(agent, actor.replace(" ", "-"))


@given(parsers.re(r'(?P<actor>the agent|someone else) connects as client "(?P<client>[^"]+)" through "(?P<route>[^"]+)"'))
@when(parsers.re(r'(?P<actor>the agent|someone else) connects as client "(?P<client>[^"]+)" through "(?P<route>[^"]+)"'))
def _connects(agent: Agent, actor: str, client: str, route: str) -> None:
    assert actor not in agent.sessions, f"{actor} is already connected"
    if route == "http":
        session = _http_client(agent, client)
    else:
        argv = shlex.split(agent.substitute(route))
        assert argv[0] == "a2kay", f"a client starts only a2kay: {route}"
        transport = StdioTransport(sys.executable, ["-m", "a2kay", *argv[1:]], env=dict(os.environ), cwd=str(agent.vault))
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
