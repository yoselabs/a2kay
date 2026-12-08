"""Fixtures, tag hooks and the engine the use-case steps share.

Every step drives the real MCP server through in-memory `fastmcp.Client` sessions, so a
scenario sees what an agent sees: tool names, argument shapes, structured results and
error envelopes. The steps live in `steps/` (see `STEPS.md` for the vocabulary); this file
holds the world they act on: the sessions, what the agent remembers between steps, the
`$` placeholders and dotted paths.
"""

from __future__ import annotations

import asyncio
import atexit
import ctypes
import itertools
import logging
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, overload, override

import pytest
from a2effect.testing import envelope_of
from a2effect.testing.steps import *  # noqa: F403 — `the call is refused with "{code}"`
from fastmcp import Client
from git_porcelain.testing import git
from mcp.shared.exceptions import McpError
from mcp.types import TextResourceContents
from mcp_steps import AGENT, ClientSlice, JsonObject, McpSessions
from mcp_steps.steps import *  # noqa: F403 — `{actor} calls "{tool}" with:`

from a2kay.app import build_components
from a2kay.serve import build_serve_server, serve_cli_endpoint
from a2kay.services.history.commits import GitHistory
from a2kay.services.search.warm import embed_batch
from tests._helpers import as_list, as_map, maps, reply_of
from tests._helpers import dig as dig_into
from tests._vault import init_test_vault

# The step modules register their steps as fixtures in their own namespace; importing
# them here makes every step visible to every domain folder. The generic ones come from the
# shelf (`mcp_steps.steps`, `a2effect.testing.steps`, above); the tag hooks are the
# `bdd-tags` pytest plugin, on whenever it is installed.
from tests.usecases.steps.assertions import *  # noqa: F403
from tests.usecases.steps.calls import *  # noqa: F403
from tests.usecases.steps.history import *  # noqa: F403
from tests.usecases.steps.jobs import *  # noqa: F403
from tests.usecases.steps.owner import *  # noqa: F403
from tests.usecases.steps.serving import *  # noqa: F403
from tests.usecases.steps.supervisor import *  # noqa: F403
from tests.usecases.steps.world import *  # noqa: F403

if TYPE_CHECKING:
    from collections.abc import Awaitable, Iterator
    from types import SimpleNamespace

    from fastmcp import FastMCP
    from fastmcp.client.transports import ClientTransport

    from a2kay.app import Components
    from a2kay.services.history.sync import HistorySync

#: The instance every scenario's vault is: the CLI's default, so the owner's commands and
#: the server meet on one lock, one config home and one derived folder.
INSTANCE = "default"

#: An on-serve service: started with the server, handed its context.
type OnServe = Callable[[SimpleNamespace], Awaitable[None]]

#: What the scenario's steps leave on the world for later steps, by name. A name with a space is also a
#: `{subject}` of the Then steps (`the server status is ...`), read through `Mapping`.
Extra = TypedDict(
    "Extra",
    {
        "cold_index": bool,
        "hold_build": threading.Event,
        "workdir": Path,
        "port": int,
        "connect": Callable[[str], ClientSlice],
        "embedded": list[str],
        "etag": str,
        "gate": object,
        "scheduler": object,
        "spoke_url": str,
        "spoke status": int,
        "supervised": object,
        "server start count": Callable[[], int],
        "menu bar": Callable[[], dict[str, object]],
        "server log": Callable[[], str],
        "model hub": bool,
        "http stop": Callable[[], None],
        "resume": tuple[threading.Event, threading.Event],
        "rerank release": threading.Event,
        "embedder release": threading.Event,
        "embedder reached": threading.Event,
        "server status": int,
        "page": str,
        "page type": str,
        "page location": str,
        "sync": "HistorySync",
        "remote": Path,
        "hand edits": list[str],
        "noted vault": dict[str, str],
    },
    total=False,
)


_PLACEHOLDER = re.compile(r"\$\{version_read%(?P<cut>[^}]*)\}|\$(?P<name>version_read|refusal_version|next_cursor|next_line|PORT|BIN)\b")


def _asks_text(queries: object) -> bool:
    """Whether a find's ``queries`` holds a text question. A ``queries`` that is no list is the verb's to refuse; it warms too."""
    if not isinstance(queries, list):
        return bool(queries)
    return any(q.get("text") if isinstance(q, dict) else q for q in queries)


def _cli_endpoint(c: Components) -> OnServe:
    """The server's CLI endpoint as an on-serve service: open until the server stops."""

    async def service(_ctx: SimpleNamespace) -> None:
        async with serve_cli_endpoint(c):
            await asyncio.Event().wait()

    return service


class _TextSessions(McpSessions):
    """``McpSessions`` that reads a reply as the agent surface sends it: once, as the first text block's JSON
    (a2kay-6cwt.17). A reply that still carries ``structured_content`` (the CLI endpoint, an error) is read from that.
    The shelf's ``result_of`` reads only the structured copy."""

    @override
    def ask(self, tool: str, args: JsonObject, actor: str = AGENT) -> tuple[JsonObject | None, JsonObject | None]:
        result = self.runner.run(self.session(actor).call_tool(tool, args, raise_on_error=False))
        if result.is_error:
            return None, self.refusal(result)
        return reply_of(result), None


@dataclass
class Clock:
    """The scenario's time: wall time plus how far the scenario moved it (`the clock moves on`).

    An offset, never a frozen instant: git stamps commits with wall time, and history sync
    compares its clock with them."""

    offset: timedelta = timedelta(0)

    def now(self) -> datetime:
        return datetime.now(UTC) + self.offset


@dataclass
class Agent:
    """The scenario's world: the vault, the server and its MCP sessions, the owner's last
    command, and what the agent remembers.

    `the agent` and `someone else` are two sessions on the same server. A third one, the
    observer, makes the reads a step needs but the actor did not make (a fresh read of an
    entity, the version an update is sent with), so no step consumes a notice the scenario
    is waiting for.

    Nothing is built until a step needs it: `a fresh vault served over MCP` builds a git
    vault, `an empty folder the owner works in` only the folder, and the first session opens
    the vault the owner made.
    """

    root: Path
    runner: asyncio.Runner
    files: Path
    elsewhere: Path
    monkeypatch: pytest.MonkeyPatch
    components: Components | None = None
    server: FastMCP | None = None
    services: tuple[OnServe, ...] = ()
    transport: tuple[str, str] = ("stdio", "127.0.0.1")
    enable_spoke: bool = False
    #: Whether the in-process server opens its CLI endpoint: only when the scenario's owner may
    #: run `a2kay` (`_runs_a2kay`). Building it composes every verb as a tool, the largest part of
    #: a scenario that never uses it.
    cli_endpoint: bool = True
    clock: Clock = field(default_factory=Clock)
    #: The MCP sessions, one per actor, and the last result or refusal (the shelf's `mcp-steps`).
    mcp: McpSessions = field(init=False)
    last: JsonObject | None = None
    error: JsonObject | None = None
    found: list[JsonObject] = field(default_factory=list)
    read_versions: dict[str, str] = field(default_factory=dict)
    last_read_version: str | None = None
    next_cursor: str | None = None
    intro: JsonObject | None = None
    local_paths: dict[str, Path] = field(default_factory=dict)
    bodies: dict[str, str] = field(default_factory=dict)
    attachment_reads: list[JsonObject] = field(default_factory=list)
    #: The owner's last command: stdout, stderr, exit code.
    output: tuple[str, str, int] | None = None
    #: Set by the scenario's steps as they need them (the scheduler, a remote, a child server).
    extra: Extra = field(default_factory=Extra)
    #: Run at teardown, last added first.
    cleanups: list[Callable[[], object]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.mcp = _TextSessions(self.runner, connect=self._connect, refusal=envelope_of)

    @property
    def vault(self) -> Path:
        return self.root / "vault"

    @property
    def workdir(self) -> Path:
        """The folder the owner's commands and the programs they start run in: the vault, or
        `elsewhere` once the owner works in another folder."""
        return Path(self.extra.get("workdir", self.vault))

    @property
    def bin(self) -> Path:
        """`$BIN`: the folder of fake programs, first on PATH."""
        return self.root / "bin"

    @property
    def port(self) -> int:
        """`$PORT`: the port of the server the scenario started; a free one when none runs."""
        if "port" not in self.extra:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                self.extra["port"] = probe.getsockname()[1]
        return self.extra["port"]

    @property
    def c(self) -> Components:
        """The open components, built over the vault on first use."""
        if self.components is None:
            self.components = build_components(INSTANCE, vault_root=self.vault)
        return self.components

    def fresh(self, plugins: tuple[str, ...] = (), *, sensitivity: bool = False) -> None:
        """A new vault, under git as production keeps one: every write is a real commit.
        ``plugins`` are test-only plugins installed into it before it opens; ``sensitivity`` sets
        ``sensitivity: on`` in its config.yml (the product default is off)."""
        assert self.components is None, "the vault is already built"
        self.components = git_vault(self.vault, plugins, sensitivity=sensitivity)

    # --- sessions -------------------------------------------------------------

    def serve(
        self,
        *,
        transport: str = "stdio",
        host: str = "127.0.0.1",
        services: tuple[OnServe, ...] = (),
        enable_spoke: bool = False,
    ) -> None:
        """Choose how the server is built, before any session opens on it.

        No on-serve service runs unless the scenario passes it: a scenario that needs one
        (the scheduler, sync, the watcher) starts it and drives it. The last session to close
        shuts the server down, and its stores with it."""
        assert not self.sessions, "the server is chosen before anyone connects"
        self.transport, self.services, self.enable_spoke = (transport, host), services, enable_spoke
        self.server = None

    def _server(self) -> FastMCP:
        if self.server is None:
            transport, host = self.transport
            # The server answers the owner's CLI on its CLI endpoint (cli-through-the-server).
            # `serve` opens it with the spoke; a scenario without the spoke opens it as the
            # first service, also after boot recovery.
            own = (_cli_endpoint(self.c),) if self.cli_endpoint else ()
            services = self.services if self.enable_spoke else (*own, *self.services)
            self.server = build_serve_server(self.c, transport=transport, host=host, services=services, enable_spoke=self.enable_spoke)
        return self.server

    @property
    def serving(self) -> bool:
        """True while this process owns the vault: an `a2kay` command then runs as another
        process, as it would beside a real server."""
        return self.components is not None

    @property
    def sessions(self) -> dict[str, ClientSlice]:
        return self.mcp.sessions

    def _connect(self, actor: str) -> ClientSlice:
        return self.extra["connect"](actor) if "connect" in self.extra else Client(self._server())

    def session(self, actor: str = AGENT) -> Client[ClientTransport]:
        client = self.mcp.session(actor)
        assert isinstance(client, Client), "every session is a fastmcp client: `_connect` and the connect steps make one"
        return client

    def stop(self) -> None:
        """Close every session (the server's lifespan ends with the last), then the stores
        and the owner lock. A build the world still holds is let go first: the server waits for it."""
        if (held := self.extra.pop("hold_build", None)) is not None:
            held.set()
        self.mcp.close()
        self.server = None
        if self.components is not None:
            self.components.close()
            self.components = None

    def close(self) -> None:
        self.stop()
        for cleanup in self.cleanups[::-1]:
            cleanup()

    # --- calls ----------------------------------------------------------------

    def warm_index(self) -> None:
        """The search index built, as serve's warm service has it by the time an agent asks."""
        self.extra.pop("cold_index", None)
        if (held := self.extra.pop("hold_build", None)) is not None:
            held.set()
        self.runner.run(self.c.retrieval.ensure_search(self.c.write_scope.guard))

    def embed(self, chunks: int | None) -> None:
        """The warm service's embedding pass: ``chunks`` pending chunks, or every one."""
        self.warm_index()
        total = 1_000_000 if chunks is None else chunks
        self.runner.run(embed_batch(self.c.search, self.c.write_scope, total))

    def count_embeds(self) -> None:
        """Count the texts the embedder computes (the hash one underneath): a text read back from the embed cache is not one."""
        from a2kay.services.search import embed  # noqa: PLC0415 — the module is replaced per scenario

        counts: list[str] = self.extra.setdefault("embedded", [])
        for name in ("embed_documents", "embed_long_documents"):
            real = getattr(embed, name)

            def counting(texts: list[str], real: Callable[[list[str]], object] = real) -> object:
                counts.extend(texts)
                return real(texts)

            self.monkeypatch.setattr(embed, name, counting)

    def embedded(self) -> int:
        """How many texts the embedder computed since the last time this asked."""
        counts: list[str] = self.extra["embedded"]
        n = len(counts)
        counts.clear()
        return n

    def call(self, tool: str, args: JsonObject, actor: str = AGENT) -> JsonObject | None:
        """Call `tool` as `actor`; the result, or the refusal, becomes the one steps see.

        The result is the structured value plus `notices`, the text blocks after the first.
        A `find` remembers its rows, a `read` its version, an `intro(kinds=[…])` its routes.
        """
        if tool == "find" and (args.get("text") or _asks_text(args.get("queries"))) and not self.extra.get("cold_index"):
            self.warm_index()
        out = self.mcp.call(tool, args, actor)
        self.last, self.error = self.mcp.last, self.mcp.error
        if out is None:
            return None
        if actor == AGENT:
            self._remember(tool, args, out)
        return out

    def _remember(self, tool: str, args: JsonObject, out: JsonObject) -> None:
        if tool == "find":
            cursor = out.get("next_cursor")
            self.found, self.next_cursor = maps(out.get("items", [])), None if cursor is None else str(cursor)
        elif tool == "read" and "meta" in out:
            version = str(dig_into(out, "meta", "version"))
            self.read_versions[str(args["ref"])] = self.read_versions[str(out["ref"])] = version
            self.last_read_version = version
        elif tool == "intro" and "kinds" in out:
            self.intro = out
        elif tool == "attachment" and "lines" in out:
            self.attachment_reads.append(out)

    def reply(self) -> JsonObject:
        """The last call's reply; a refused call has none."""
        assert self.last is not None, f"the call was refused: {self.error}"
        return self.last

    def ok(self, tool: str, args: JsonObject, actor: str = AGENT) -> JsonObject:
        out = self.call(tool, args, actor)
        assert self.error is None, f"{tool} {args} was refused: {self.error}"
        assert out is not None
        return out

    def peek(self, ref: str) -> JsonObject:
        """A fresh read of `ref` by the observer, or `{"error": <envelope>}` when it is refused.

        It never replaces the result or the refusal."""
        out, error = self.mcp.ask("read", {"ref": ref}, actor="observer")
        if error is not None:
            return {"error": error}
        assert out is not None
        out.pop("notices")
        return out

    def expects_body(self, kind: str) -> bool:
        """Whether a `kind` entity is refused with no body, read by the observer from `intro(kinds=[…])`."""
        out, error = self.mcp.ask("intro", {"kinds": [kind], "purpose": "write"}, actor="observer")
        assert error is None and out is not None, f"intro(kinds={kind!r}) was refused: {error}"
        policy = as_map(as_map(as_list(out["kinds"])[0]).get("body", {})).get("policy")
        return policy == "expected"

    def entity(self, ref: str) -> JsonObject:
        out = self.peek(ref)
        assert "error" not in out, f"{ref} could not be read: {out['error']}"
        return out

    def read_resource(self, uri: str) -> None:
        try:
            contents = self.runner.run(self.session().read_resource(uri))
        except McpError as exc:
            self.last = None
            self.error = {"message": exc.error.message}
            return
        self.last = {"text": "".join(c.text for c in contents if isinstance(c, TextResourceContents))}
        self.error = None

    def tool_list(self) -> dict[str, object]:
        tools = self.runner.run(self.session().list_tools())
        return {t.name: t.inputSchema.get("properties", {}) for t in tools}

    # --- what a tool call is sent with ----------------------------------------

    def prepare(self, tool: str, args: JsonObject) -> JsonObject:
        """The arguments as the call sends them (STEPS.md "Tool calls")."""
        ref = args.get("ref")
        out = self.substitute({k: v for k, v in args.items() if k != "items"}, str(ref) if ref is not None else None)
        self._with_version(tool, out)
        self._desk_files(out)
        if "items" in args:
            beside = frozenset(out)
            out["items"] = [self._prepared_item(tool, item, beside) for item in as_list(args["items"] or [])]
        return out

    def _prepared_item(self, tool: str, item: object, beside: frozenset[str]) -> object:
        """One batch item as it is sent: its placeholders read against its own `ref`, its version added
        (unless it, with the call's own arguments beside `items`, only adds or removes members)."""
        if not isinstance(item, dict):
            return item
        ref = item.get("ref")
        out = self.substitute(item, str(ref) if ref is not None else None)
        self._with_version(tool, out, beside)
        self._desk_files(out)
        return out

    def _with_version(self, tool: str, out: JsonObject, beside: frozenset[str] = frozenset()) -> None:
        """An `update` or `delete` of `out["ref"]` sent with no `version` gets the entity's current one."""
        members_only = tool == "update" and set(out) | beside <= {"ref", "add", "remove"}
        ref = out.get("ref")
        if tool in {"update", "delete"} and "version" not in out and ref is not None and not members_only:
            current = self.peek(str(ref))
            if "meta" in current:
                out["version"] = dig_into(current, "meta", "version")

    def _desk_files(self, args: JsonObject) -> None:
        """`attach` and `body_file` in `args`, a plain name or a `local_file`, pointed at the desk."""
        for argument in ("attach", "body_file"):
            given = args.get(argument)
            if isinstance(given, str):
                args[argument] = self.local_file(given)
            elif isinstance(given, dict) and isinstance(given.get("local_file"), str):
                given["local_file"] = self.local_file(given["local_file"])

    def local_file(self, name: str) -> str:
        """A bare name is the desk file of that name; a path is sent as given."""
        if "/" in name:
            return name
        return str(self.local_paths.get(name, self.files / name))

    @overload
    def substitute(self, value: str, ref: str | None = None) -> str: ...
    @overload
    def substitute(self, value: JsonObject, ref: str | None = None) -> JsonObject: ...
    @overload
    def substitute(self, value: object, ref: str | None = None) -> object: ...
    def substitute(self, value: object, ref: str | None = None) -> object:
        """`value` with every `$` placeholder replaced, `ref` naming whose version is meant."""
        if isinstance(value, dict):
            return {k: self.substitute(v, ref) for k, v in value.items()}
        if isinstance(value, list):
            return [self.substitute(v, ref) for v in value]
        if isinstance(value, str):
            return _PLACEHOLDER.sub(lambda m: self._placeholder(m, ref), value)
        return value

    def _placeholder(self, match: re.Match[str], ref: str | None) -> str:
        name = match.group("name") or "version_read"
        if name == "PORT":
            return str(self.port)
        if name == "BIN":
            return str(self.bin)
        if name == "version_read":
            version = self.read_versions.get(ref) if ref is not None else None
            version = version or self.last_read_version
            assert version is not None, "no read to take $version_read from"
            cut = match.group("cut")
            return version.removesuffix(cut) if cut else version
        if name == "refusal_version":
            assert self.error is not None, "no refusal to take $refusal_version from"
            return str(dig_into(self.error, "details", "current", "meta", "version"))
        if name == "next_cursor":
            assert self.next_cursor is not None, "the last find page has no next_cursor"
            return self.next_cursor
        assert self.attachment_reads, "no attachment read to take $next_line from"
        return str(int(str(self.attachment_reads[-1]["lines"]).split("-")[-1]) + 1)


#: Committed vault templates, one per (plugins, sensitivity), built on first use in this process
#: (one per xdist worker) under a folder removed at exit.
_GIT_VAULT_TEMPLATES: dict[tuple[tuple[str, ...], bool], Path] = {}
_TEMPLATE_HOME: list[Path] = []


def _git_vault_template(plugins: tuple[str, ...], sensitivity: bool) -> Path:
    """A vault as production keeps it, built once: `git init`, `a2kay init` and the test kinds, one commit.

    The files hold no absolute path (the stores and their config live under the config root, not in
    the vault), so a copy of the folder is the same vault. Built with real git: the first scenario
    of each worker pays for it, the rest copy."""
    key = (plugins, sensitivity)
    if key not in _GIT_VAULT_TEMPLATES:
        if not _TEMPLATE_HOME:
            home = Path(tempfile.mkdtemp(prefix="a2kay-vault-template-"))
            atexit.register(shutil.rmtree, home, ignore_errors=True)
            _TEMPLATE_HOME.append(home)
        template = _TEMPLATE_HOME[0] / str(len(_GIT_VAULT_TEMPLATES))
        template.mkdir()
        git(template, "init", "-q", "-b", "main")
        init_test_vault(
            INSTANCE, vault_root=template, config_root=_TEMPLATE_HOME[0] / "config", fixture_plugins=plugins, sensitivity=sensitivity
        )
        git(template, "add", "-A")
        git(template, "commit", "-qm", "bootstrap")
        _GIT_VAULT_TEMPLATES[key] = template
    return _GIT_VAULT_TEMPLATES[key]


def _clone_tree(source: Path, dest: Path) -> None:
    """Copy a folder; on APFS as one `clonefile(2)` call, else file by file.

    The template is ~95 files (`.git` included); copying them one by one cost ~0.1 s of syscalls per
    scenario and was the largest shared cost of the use-case suite (2026-12-01 profile, a2kay-8dei).
    A clone shares the data blocks copy-on-write, so a scenario writing into its vault never touches
    the template. `dest` may exist only if empty (clonefile needs it absent)."""
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None, use_errno=True)
        try:
            if dest.is_dir() and not any(dest.iterdir()):
                dest.rmdir()
            if libc.clonefile(os.fsencode(source), os.fsencode(dest), 0) == 0:
                return
        except OSError:
            pass
        shutil.rmtree(dest, ignore_errors=True)  # a half-made clone: start the copy clean
    shutil.copytree(source, dest, dirs_exist_ok=True)


def git_vault(vault: Path, plugins: tuple[str, ...] = (), *, sensitivity: bool = False) -> Components:
    """A vault as production keeps it: a git repository with history on (design §3a).

    A copy of the worker's committed template (`_git_vault_template`), opened, so the tree is
    clean when the server's boot recovery looks. The identity is the hermetic env's."""
    _clone_tree(_git_vault_template(plugins, sensitivity), vault)
    return build_components(INSTANCE, vault_root=vault)


@pytest.fixture
def mcp_world(agent: Agent) -> Agent:
    """The world `mcp_steps.steps` drives: the agent's (`{actor} calls "{tool}" with:`)."""
    return agent


@pytest.fixture
def outcome(agent: Agent) -> Agent:
    """The last result or refusal `a2effect.testing.steps` reads."""
    return agent


def _runs_a2kay(request: pytest.FixtureRequest) -> bool:
    """Whether a step of this scenario (its background included) may run `a2kay`: names it, or
    takes it from an Examples row (a `<placeholder>`). True when the test is no scenario."""
    scenario = getattr(request.node.function, "__scenario__", None)
    if scenario is None:
        return True
    return any("a2kay" in step.name or "<" in step.name for step in scenario.steps)


@pytest.fixture
def agent(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Agent]:
    files, elsewhere, fakes = tmp_path / "desk", tmp_path / "elsewhere", tmp_path / "bin"
    for folder in (files, elsewhere, fakes):
        folder.mkdir()
    # `$BIN` comes first: a fake there wins over the hermetic env's refusing `launchctl`.
    monkeypatch.setenv("PATH", f"{fakes}{os.pathsep}{os.environ['PATH']}")
    with asyncio.Runner() as runner:
        world = Agent(
            root=tmp_path, runner=runner, files=files, elsewhere=elsewhere, monkeypatch=monkeypatch, cli_endpoint=_runs_a2kay(request)
        )
        try:
            yield world
        finally:
            try:
                world.stop()
            finally:
                world.close()


@pytest.fixture(autouse=True)
def _mcp_server_log(caplog: pytest.LogCaptureFixture) -> None:
    """A failed scenario prints what the in-process server's MCP layer logged: a handshake that gets no
    answer (the gate's one flake, 2026-11-10) otherwise leaves only the client's timeout to read."""
    for name in ("mcp", "fastmcp", "uvicorn.error"):
        caplog.set_level(logging.DEBUG, logger=name)


@pytest.fixture(autouse=True)
def _recorded_commits(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A scenario's history records each commit instead of running `git commit`, unless it is tagged `@real_git`.

    Everything before the commit runs as in production: the refuse-list, the LFS decision, the trailers and
    the lock. LFS counts as ready. On the owner's Mac each write paid about 100 ms of git processes and a
    fresh vault 160 ms of LFS setup, two thirds of a write-heavy scenario (a2kay-jvwc, reversing a2kay-myym).
    A scenario that reads what git holds (a log, a version at a commit, a sync) is tagged `@real_git`; the
    `history/` domain is, whole. A child a2kay process is not patched and commits for real.
    """
    if request.node.get_closest_marker("real_git") is not None:
        return
    made = itertools.count(1)

    def recorded(self: GitHistory, paths: list[str], label: str, author: object, trailers: object) -> str:
        del self, paths, label, author, trailers
        return f"{next(made):040x}"

    monkeypatch.setattr(GitHistory, "_commit_paths", recorded)
    monkeypatch.setattr(GitHistory, "lfs_ready", lambda self: True)
