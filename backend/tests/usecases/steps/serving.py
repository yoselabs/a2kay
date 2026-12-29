from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

import httpx
from any_proc.testing import kill_group, start_child
from fastmcp import Client
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport
from mcp.shared.exceptions import McpError
from mcp.types import Implementation
from pytest_bdd import given, parsers, then, when

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.core.vault.layout import VaultLayout
from a2kay.serve import HttpServer
from a2kay.services.search import embed, model_cache, rerank
from a2kay.services.search import warm as search_warm
from a2kay.services.search.model_cache import ModelCache, ModelFile
from a2kay.transport.readiness import Readiness
from a2kay.transport.stage_log import log_stages
from tests.usecases.steps.jobs import wait_until

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from mcp_steps import ClientSlice

    from a2kay.services.search.model_cache import FileProgress
    from a2kay.transport.readiness import Event, Stage
    from tests.usecases.conftest import Agent

_START_TIMEOUT = 90.0
_HANDSHAKE_TRIES = 3
_HANDSHAKE_WAIT = 20.0


def _url(agent: Agent) -> str:
    return f"http://127.0.0.1:{agent.port}/mcp/"


def _http_client(agent: Agent, name: str) -> Client[StreamableHttpTransport]:
    transport = StreamableHttpTransport(_url(agent))
    return Client(transport, client_info=Implementation(name=name, version="1"), init_timeout=_HANDSHAKE_WAIT)


def _wait_for_start_log(agent: Agent, exited: Callable[[], bool], expected: str = "ready", start: int = 0) -> None:
    path = agent.root / "serve.log"
    agent.runner.run(
        wait_until(lambda: f"a2kay: {expected}" in path.read_text(encoding="utf-8")[start:] or exited(), within=_START_TIMEOUT)
    )


@given("the vault is served over HTTP")
def _served_over_http(agent: Agent) -> None:
    assert agent.components is None, "this process already owns the vault"
    log = (agent.root / "serve.log").open("w")
    child = start_child(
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
    while not _ready(agent):
        assert child.poll() is None, (agent.root / "serve.log").read_text()
        assert time.monotonic() < deadline, f"the server was not ready within {_START_TIMEOUT}s"
        time.sleep(0.05)
    _wait_for_start_log(agent, lambda: child.poll() is not None)
    assert child.poll() is None, (agent.root / "serve.log").read_text(encoding="utf-8")
    agent.extra["connect"] = lambda actor: _http_client(agent, actor.replace(" ", "-"))


_FROM_THIS_PROCESS = (
    r"the vault is served over HTTP from this process"
    r'(?:, paused at its "(?P<pause>[^"]+)" stage|(?P<refuses>, and it refuses to start))?$'
)


def _ready(agent: Agent, *, starting: bool = False) -> bool:
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{agent.port}/healthz", timeout=5):
            return True
    except urllib.error.HTTPError as exc:
        return starting and exc.code == 503
    except OSError:
        return False


@given("the first HTTP health probe sees a closed listener")
def _first_health_probe_refused(agent: Agent) -> None:
    original: Callable[..., object] = urllib.request.OpenerDirector.open
    refused = False

    def open_(opener: object, url: object, *args: object, **kwargs: object) -> object:
        nonlocal refused
        if not refused and url == f"http://127.0.0.1:{agent.port}/healthz":
            refused = True
            msg = "listener is not bound yet"
            raise urllib.error.URLError(ConnectionRefusedError(msg))
        return original(opener, url, *args, **kwargs)

    agent.monkeypatch.setattr(urllib.request.OpenerDirector, "open", open_)


@given(parsers.re(_FROM_THIS_PROCESS))
@when(parsers.re(_FROM_THIS_PROCESS))
def _served_from_this_process(agent: Agent, pause: str | None, refuses: str | None) -> None:
    assert agent.components is None, "this process already owns the vault"
    from tests.usecases.conftest import INSTANCE  # noqa: PLC0415

    readiness = Readiness()
    log = (agent.root / "serve.log").open("a", encoding="utf-8")
    log_start = len((agent.root / "serve.log").read_text(encoding="utf-8"))
    undo_log = log_stages(readiness, log)
    settled, held, resume = threading.Event(), threading.Event(), threading.Event()

    def watch(event: Event, stage: Stage) -> None:
        if event in ("ready", "refused"):
            settled.set()
        if event == "progress" and stage.name == pause and not held.is_set():
            held.set()
            _ = resume.wait(_START_TIMEOUT)

    unsubscribe = readiness.subscribe(watch)
    models = ModelCache.from_env() if "model hub" in agent.extra else None
    server = HttpServer(INSTANCE, readiness=readiness, port=agent.port, vault_root=agent.vault, models=models)
    failed: list[BaseException] = []

    def run() -> None:
        try:
            server.run()
        except BaseException as exc:  # noqa: BLE001
            failed.append(exc)
        finally:
            undo_log()
            settled.set()

    thread = threading.Thread(target=run, name="a2kay-serve", daemon=True)
    thread.start()

    def stop() -> None:
        resume.set()
        server.stop()
        thread.join(_START_TIMEOUT)
        unsubscribe()
        log.close()

    agent.cleanups.append(stop)
    agent.extra["http stop"] = stop
    reached = held if pause is not None else settled
    assert reached.wait(_START_TIMEOUT), f"the server did not reach {pause or 'ready'} within {_START_TIMEOUT}s"
    if pause is None:
        _wait_for_start_log(agent, lambda: not thread.is_alive(), "refused" if refuses is not None else "ready", log_start)
    if refuses is not None:
        thread.join(_START_TIMEOUT)
        assert failed, "the server started"
        return
    assert not failed, f"the server did not start: {failed[0]!r}"
    agent.runner.run(wait_until(lambda: _ready(agent, starting=True), within=_START_TIMEOUT))
    agent.extra["resume"] = (resume, settled, thread, log_start)


@when("the HTTP server restarts")
def _http_server_restarts(agent: Agent) -> None:
    agent.mcp.close()
    stop = agent.extra.pop("http stop")
    agent.cleanups.remove(stop)
    stop()
    _served_from_this_process(agent, None, None)


@given(parsers.re(r"the search warm-up runs at once, and its rerankers (?P<behaviour>wait until released|fail to load)$"))
def _warm_up_rerankers(agent: Agent, behaviour: str) -> None:
    release = threading.Event()
    agent.extra["rerank release"] = release
    agent.monkeypatch.setattr(search_warm, "SETTLE", 0.0)
    agent.monkeypatch.setattr(search_warm, "TICK", 0.01)

    def load(model: str = rerank.DEFAULT) -> None:
        if behaviour == "fail to load":
            msg = f"no reranker {model}"
            raise SearchAssetMissingError(msg, details={"asset": "rerank_model"})
        assert release.wait(_START_TIMEOUT), f"{model} was never let go"

    agent.monkeypatch.setattr(rerank, "load", load)


@given(parsers.re(r"the search warm-up runs at once, and its embedder holds after (?P<batches>\d+) batch(?:es)?$"))
def _warm_up_embedder_holds(agent: Agent, batches: str) -> None:
    release, reached, calls = threading.Event(), threading.Event(), [0]
    agent.extra["embedder release"] = release
    agent.extra["embedder reached"] = reached
    agent.monkeypatch.setattr(search_warm, "SETTLE", 0.0)
    agent.monkeypatch.setattr(search_warm, "TICK", 0.01)
    real = embed._hash.embed_documents

    def hold(texts: list[str]) -> list[list[float]]:
        if calls[0] >= int(batches):
            reached.set()
            assert release.wait(_START_TIMEOUT), "the embedder was never let go"
        calls[0] += 1
        return list(real(texts))

    agent.monkeypatch.setattr(embed._hash, "embed_documents", hold)


@when("the embedder is held")
def _embedder_is_held(agent: Agent) -> None:
    assert agent.extra["embedder reached"].wait(_START_TIMEOUT), "the embedder never reached its hold"
    deadline = time.monotonic() + _START_TIMEOUT
    while search_warm.status([]).get("coverage") is None or search_warm.status([])["coverage"]["pass"] != "embedding":  # type: ignore[index]
        assert time.monotonic() < deadline, "the pass never reported its hold"
        time.sleep(0.01)


@when("the embedder is released")
def _embedder_is_released(agent: Agent) -> None:
    agent.extra["embedder release"].set()
    deadline = time.monotonic() + _START_TIMEOUT
    while (search_warm.status([]).get("coverage") or {}).get("pass") != "idle":  # type: ignore[attr-defined]
        assert time.monotonic() < deadline, "the embedder pass did not finish"
        time.sleep(0.01)


@when("the rerank warm-up finishes")
def _rerank_warm_up_finishes(agent: Agent) -> None:
    agent.extra["rerank release"].set()
    models = search_warm.rerank_models()
    deadline = time.monotonic() + _START_TIMEOUT
    while "warming" in (rerank.status(models)["state"], search_warm.status(models)["embedder"]):
        assert time.monotonic() < deadline, "the rerank warm-up did not finish"
        time.sleep(0.01)


@when("the server resumes")
def _server_resumes(agent: Agent) -> None:
    resume, settled, thread, log_start = agent.extra["resume"]
    resume.set()
    assert settled.wait(_START_TIMEOUT), f"the server did not finish starting within {_START_TIMEOUT}s"
    _wait_for_start_log(agent, lambda: not thread.is_alive(), start=log_start)


_INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "caller", "version": "1"}},
}


@when(parsers.re(r'a caller reaches the server(?: as host "(?P<host>[^"]+)")?$'))
def _reach_server(agent: Agent, host: str | None) -> None:
    agent.extra["server status"] = _initialize(agent, _url(agent), host=host)


@when(parsers.re(r'a caller reaches the CLI endpoint(?: as host "(?P<host>[^"]+)"| from origin "(?P<origin>[^"]+)")?$'))
def _reach_cli_endpoint(agent: Agent, host: str | None, origin: str | None) -> None:
    from tests.usecases.conftest import INSTANCE  # noqa: PLC0415

    url = VaultLayout.resolve(INSTANCE, agent.vault).cli_url_path.read_text(encoding="utf-8").strip()
    agent.extra["server status"] = _initialize(agent, url, host=host, origin=origin)


def _initialize(agent: Agent, url: str, *, host: str | None = None, origin: str | None = None) -> int:
    headers = {"accept": "application/json, text/event-stream"}
    if host is not None:
        headers["host"] = agent.substitute(host)
    if origin is not None:
        headers["origin"] = origin
    return httpx.post(url, json=_INITIALIZE, headers=headers).status_code


_FROM = r'(?: as host "(?P<host>[^"]+)"| from origin "(?P<origin>[^"]+)"| (?P<page>from a page on another site|from the UI\'s own page))?'


def _browser_headers(agent: Agent, host: str | None, origin: str | None, page: str | None) -> dict[str, str]:
    headers: dict[str, str] = {}
    if host is not None:
        headers["host"] = agent.substitute(host)
    if origin is not None:
        headers["origin"] = agent.substitute(origin)
    if page == "from a page on another site":
        headers["sec-fetch-site"] = "cross-site"
    elif page is not None:
        headers |= {"origin": f"http://127.0.0.1:{agent.port}", "sec-fetch-site": "same-origin"}
    return headers


def _owner_call(agent: Agent, verb: str, arguments: dict[str, object], headers: dict[str, str]) -> httpx.Response:
    base = f"http://127.0.0.1:{agent.port}"
    operation = httpx.get(f"{base}/openapi.json").json()["paths"].get(f"/v1/{verb}", {})
    flat = {key: value for key, value in arguments.items() if value is None or isinstance(value, str | int | float | bool)}
    if "get" in operation and len(flat) == len(arguments):
        return httpx.get(f"{base}/v1/{verb}", params=flat, headers=headers)
    return httpx.post(f"{base}/v1/{verb}", json=arguments, headers=headers)


def _keep(agent: Agent, reply: httpx.Response) -> None:
    agent.extra["server status"] = reply.status_code
    agent.extra["page type"] = reply.headers.get("content-type", "")
    agent.extra["etag"] = reply.headers.get("etag", "")
    agent.last = reply.json() if reply.headers.get("content-type", "").split(";")[0].endswith("json") else None


@when(parsers.re(rf'the owner\'s browser asks for "(?P<verb>[^"]+)" over the server\'s API{_FROM}:$'))
def _ask_owner_api(agent: Agent, verb: str, docstring: str, *, host: str | None, origin: str | None, page: str | None) -> None:
    _keep(agent, _owner_call(agent, verb, json.loads(docstring), _browser_headers(agent, host, origin, page)))


@when(parsers.re(r'the owner\'s browser asks for "(?P<verb>[^"]+)" again with the ETag it kept:$'))
def _ask_owner_api_again(agent: Agent, verb: str, docstring: str) -> None:
    headers = {"if-none-match": agent.extra["etag"]}
    _keep(agent, _owner_call(agent, verb, json.loads(docstring), headers))


@when(parsers.re(r'the owner\'s browser asks for "(?P<verb>[^"]+)" again with the ETag it kept until it is answered 304:$'))
def _ask_owner_api_until_304(agent: Agent, verb: str, docstring: str) -> None:
    deadline = time.monotonic() + _START_TIMEOUT
    while True:
        _keep(agent, _owner_call(agent, verb, json.loads(docstring), {"if-none-match": agent.extra["etag"]}))
        if agent.extra["server status"] == 304:
            return
        assert time.monotonic() < deadline, f"never answered 304; last status {agent.extra['server status']}"
        time.sleep(0.05)


@when(parsers.re(rf'the owner\'s browser opens "(?P<path>[^"]+)"{_FROM}$'))
def _open_page(agent: Agent, path: str, *, host: str | None, origin: str | None, page: str | None) -> None:
    headers = _browser_headers(agent, host, origin, page)
    reply = httpx.get(f"http://127.0.0.1:{agent.port}{path}", follow_redirects=False, headers=headers)
    agent.extra["server status"] = reply.status_code
    agent.extra["page"] = reply.text
    agent.extra["page type"] = reply.headers.get("content-type", "")
    agent.extra["page location"] = reply.headers.get("location", "")


@then(parsers.re(r'the page (?P<what>says|does not say) "(?P<text>[^"]+)"$'))
def _page_says(agent: Agent, what: str, text: str) -> None:
    page = agent.extra["page"]
    assert (text in page) is (what == "says"), f"the page {what} {text!r}? it is: {page[:300]!r}"


@then(parsers.re(r'the page is served as "(?P<kind>[^"]+)"$'))
def _page_type(agent: Agent, kind: str) -> None:
    assert agent.extra["page type"].startswith(kind), agent.extra["page type"]


@then(parsers.re(r'the browser is sent to "(?P<path>[^"]+)"$'))
def _page_location(agent: Agent, path: str) -> None:
    assert agent.extra["page location"] == path


_CONNECT_TIMEOUT_SECONDS = 60.0


@given(parsers.re(r'(?P<actor>the agent|someone else) connects as client "(?P<client>[^"]+)" through "(?P<route>[^"]+)"'))
@when(parsers.re(r'(?P<actor>the agent|someone else) connects as client "(?P<client>[^"]+)" through "(?P<route>[^"]+)"'))
def _connects(agent: Agent, actor: str, client: str, route: str) -> None:
    assert actor not in agent.sessions, f"{actor} is already connected"

    def make() -> ClientSlice:
        if route == "http":
            return _http_client(agent, client)
        argv = shlex.split(agent.substitute(route))
        assert argv[0] == "a2kay", f"a client starts only a2kay: {route}"
        transport = StdioTransport(sys.executable, ["-m", "a2kay", *argv[1:]], env=dict(os.environ), cwd=str(agent.workdir))
        return Client(transport, client_info=Implementation(name=client, version="1"), init_timeout=_START_TIMEOUT)

    for attempt in range(_HANDSHAKE_TRIES):
        session = make()
        try:
            agent.runner.run(asyncio.wait_for(session.__aenter__(), timeout=_CONNECT_TIMEOUT_SECONDS))
        except (RuntimeError, McpError, TimeoutError):
            if attempt == _HANDSHAKE_TRIES - 1:
                from sse_starlette import sse  # noqa: PLC0415

                state = f"AppStatus.should_exit={sse.AppStatus.should_exit}, SIGTERM handler={signal.getsignal(signal.SIGTERM)!r}"
                msg = f"{_HANDSHAKE_TRIES} handshakes failed ({state})"
                raise AssertionError(msg) from None
        else:
            agent.sessions[actor] = session
            break


@when(parsers.re(r"the server (?P<event>stops|starts)$"))
def _server_event(agent: Agent, event: str) -> None:
    if event == "stops":
        agent.stop()
    else:
        assert agent.components is None, "the server is already running"
        agent.session()


def _fake_content(file: ModelFile) -> bytes:
    return f"{file.repo}/{file.name}@{file.revision}\n".encode() * 64


def _fake_pins() -> tuple[ModelFile, ...]:
    out: list[ModelFile] = []
    for real in model_cache.PINNED:
        content = _fake_content(real)
        out.append(ModelFile(real.repo, real.revision, real.name, len(content), hashlib.sha256(content).hexdigest()))
    return tuple(out)


class _FakeHub:
    def __init__(self, reason: str | None = None) -> None:
        self._reason = reason

    def __call__(self, file: ModelFile, cache: Path, progress: FileProgress) -> Path:
        if self._reason is not None:
            raise OSError(self._reason)
        content = _fake_content(file)
        path = model_cache.snapshot_path(cache, file)
        path.parent.mkdir(parents=True, exist_ok=True)
        step = len(content) // 4 + 1
        with path.open("wb") as out:
            for at in range(0, len(content), step):
                _ = out.write(content[at : at + step])
                progress(min(at + step, len(content)))
        return path


@given(parsers.re(r"the model cache (?P<state>is empty|holds the pinned models)$"))
def _model_cache(agent: Agent, state: str) -> None:
    agent.monkeypatch.setenv("HF_HOME", str(agent.root / "hf"))
    agent.monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    agent.monkeypatch.setattr(model_cache, "PINNED", _fake_pins())
    if state == "holds the pinned models":
        held = ModelCache.from_env()
        ModelCache(held.cache, held.files, _FakeHub()).pull()


@given(parsers.re(r'the model hub (?:(?P<serves>serves the pinned models)|fails with "(?P<reason>[^"]+)")$'))
@when(parsers.re(r'the model hub (?:(?P<serves>serves the pinned models)|fails with "(?P<reason>[^"]+)")$'))
def _model_hub(agent: Agent, serves: str | None, reason: str | None) -> None:
    assert serves is not None or reason is not None
    agent.monkeypatch.setattr(model_cache, "fetch_from_hub", _FakeHub(reason))
    agent.extra["model hub"] = True
