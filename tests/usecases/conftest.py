"""Fixtures, tag hooks and the engine the use-case steps share.

Every step drives the real MCP server through in-memory `fastmcp.Client` sessions, so a
scenario sees what an agent sees: tool names, argument shapes, structured results and
error envelopes. The steps live in `steps/` (see `STEPS.md` for the vocabulary); this file
holds the world they act on: the sessions, what the agent remembers between steps, the
`$` placeholders and dotted paths.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest
from fastmcp import Client
from mcp.shared.exceptions import McpError
from mcp.types import TextContent, TextResourceContents

from a2kay.app import build_components
from a2kay.serve import build_serve_server
from tests._history import RecordingHistory
from tests._vault import init_and_build

# The step modules register their steps as fixtures in their own namespace; importing
# them here makes every step visible to every domain folder.
from tests.usecases.steps.assertions import *  # noqa: F403
from tests.usecases.steps.calls import *  # noqa: F403
from tests.usecases.steps.history import *  # noqa: F403
from tests.usecases.steps.jobs import *  # noqa: F403
from tests.usecases.steps.owner import *  # noqa: F403
from tests.usecases.steps.serving import *  # noqa: F403
from tests.usecases.steps.supervisor import *  # noqa: F403
from tests.usecases.steps.world import *  # noqa: F403

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from fastmcp import FastMCP

    from a2kay.app import Components

#: The instance every scenario's vault is: the CLI's default, so the owner's commands and
#: the server meet on one lock, one config home and one derived folder.
INSTANCE = "default"

#: The actor phrases of STEPS.md mapped to the session each one speaks through.
AGENT, SOMEONE_ELSE = "the agent", "someone else"

_PLACEHOLDER = re.compile(r"\$\{version_read%(?P<cut>[^}]*)\}|\$(?P<name>version_read|refusal_version|next_cursor|next_line|PORT|BIN)\b")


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
    #: Build the vault under git (every `@git` scenario, and the nightly matrix) or plain, with
    #: the recording history (the gate and the loop, design §3a-revised).
    under_git: bool = True
    #: Every recording history a build made, restarts included; the invariant reads them all.
    histories: list[RecordingHistory] = field(default_factory=list)
    server: FastMCP | None = None
    services: tuple[Any, ...] = ()
    transport: tuple[str, str] = ("stdio", "127.0.0.1")
    enable_spoke: bool = False
    clock: Clock = field(default_factory=Clock)
    sessions: dict[str, Client[Any]] = field(default_factory=dict)
    last: Any = None
    error: dict[str, Any] | None = None
    found: list[dict[str, Any]] = field(default_factory=list)
    read_versions: dict[str, str] = field(default_factory=dict)
    last_read_version: str | None = None
    next_cursor: str | None = None
    intro: dict[str, Any] | None = None
    local_paths: dict[str, Path] = field(default_factory=dict)
    bodies: dict[str, str] = field(default_factory=dict)
    attachment_reads: list[dict[str, Any]] = field(default_factory=list)
    #: The owner's last command: stdout, stderr, exit code.
    output: tuple[str, str, int] | None = None
    #: Set by the scenario's steps as they need them (the scheduler, a remote, a child server).
    extra: dict[str, Any] = field(default_factory=dict)
    #: Run at teardown, last added first.
    cleanups: list[Any] = field(default_factory=list)

    @property
    def vault(self) -> Path:
        return self.root / "vault"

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
        return int(self.extra["port"])

    @property
    def c(self) -> Components:
        """The open components, built over the vault on first use."""
        if self.components is None:
            self.components = build_components(INSTANCE, vault_root=self.vault)
        return self.components

    def fresh(self) -> None:
        """A new vault: under git for a `@git` scenario and the nightly matrix
        (`A2KAY_USECASES_GIT=1`); otherwise plain, where the recording history stands in for
        git and every write still goes through the refuse-list (design §3a-revised)."""
        assert self.components is None, "the vault is already built"
        self.components = git_vault(self.vault) if self.under_git else init_and_build(INSTANCE, vault_root=self.vault)

    # --- sessions -------------------------------------------------------------

    def serve(
        self,
        *,
        transport: str = "stdio",
        host: str = "127.0.0.1",
        services: tuple[Any, ...] = (),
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
            self.server = build_serve_server(self.c, transport=transport, host=host, services=self.services, enable_spoke=self.enable_spoke)
        return self.server

    @property
    def serving(self) -> bool:
        """True while this process owns the vault: an `a2kay` command then runs as another
        process, as it would beside a real server."""
        return self.components is not None

    def session(self, actor: str = AGENT) -> Client[Any]:
        if actor not in self.sessions:
            client: Client[Any] = self.extra["connect"](actor) if "connect" in self.extra else Client(self._server())
            self.runner.run(client.__aenter__())
            self.sessions[actor] = client
        return self.sessions[actor]

    def stop(self) -> None:
        """Close every session (the server's lifespan ends with the last), then the stores
        and the owner lock."""
        for client in list(self.sessions.values())[::-1]:
            self.runner.run(client.__aexit__(None, None, None))
        self.sessions.clear()
        self.server = None
        if self.components is not None:
            self.components.close()
            self.components = None

    def close(self) -> None:
        self.stop()
        for cleanup in self.cleanups[::-1]:
            cleanup()

    # --- calls ----------------------------------------------------------------

    def call(self, tool: str, args: dict[str, Any], actor: str = AGENT) -> Any:
        """Call `tool` as `actor`; the result, or the refusal, becomes the one steps see.

        The result is the structured value plus `notices`, the text blocks after the first.
        A `find` remembers its rows, a `read` its version, an `intro` its map.
        """
        result = self.runner.run(self.session(actor).call_tool(tool, args, raise_on_error=False))
        if result.is_error:
            self.last, self.error = None, _envelope(result)
            return None
        out: dict[str, Any] = dict(result.structured_content or {})
        out["notices"] = [block.text for block in result.content[1:] if isinstance(block, TextContent)]
        self.last, self.error = out, None
        if actor == AGENT:
            self._remember(tool, args, out)
        return out

    def _remember(self, tool: str, args: dict[str, Any], out: dict[str, Any]) -> None:
        if tool == "find":
            self.found, self.next_cursor = out.get("items", []), out.get("next_cursor")
        elif tool == "read" and "meta" in out:
            version = str(out["meta"]["version"])
            self.read_versions[str(args["ref"])] = self.read_versions[str(out["ref"])] = version
            self.last_read_version = version
        elif tool == "intro" and "map" in out:
            self.intro = out
        elif tool == "attachment" and "lines" in out:
            self.attachment_reads.append(out)

    def ok(self, tool: str, args: dict[str, Any], actor: str = AGENT) -> Any:
        out = self.call(tool, args, actor)
        assert self.error is None, f"{tool} {args} was refused: {self.error}"
        return out

    def peek(self, ref: str) -> dict[str, Any]:
        """A fresh read of `ref` by the observer, or `{"error": <envelope>}` when it is refused.

        It never replaces the result or the refusal."""
        result = self.runner.run(self.session("observer").call_tool("read", {"ref": ref}, raise_on_error=False))
        if result.is_error:
            return {"error": _envelope(result)}
        out: dict[str, Any] = dict(result.structured_content or {})
        return out

    def entity(self, ref: str) -> dict[str, Any]:
        out = self.peek(ref)
        assert "error" not in out, f"{ref} could not be read: {out['error']}"
        return out

    def read_resource(self, uri: str) -> None:
        try:
            contents = self.runner.run(self.session().read_resource(uri))
        except McpError as exc:
            self.last, self.error = None, {"message": exc.error.message}
            return
        self.last, self.error = {"text": "".join(c.text for c in contents if isinstance(c, TextResourceContents))}, None

    def tool_list(self) -> dict[str, Any]:
        tools = self.runner.run(self.session().list_tools())
        return {t.name: t.inputSchema.get("properties", {}) for t in tools}

    # --- what a tool call is sent with ----------------------------------------

    def prepare(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """The arguments as the call sends them (STEPS.md "Tool calls")."""
        ref = args.get("ref")
        out: dict[str, Any] = self.substitute(args, str(ref) if ref is not None else None)
        if tool in {"update", "delete"} and "version" not in out and ref is not None:
            current = self.peek(str(ref))
            if "meta" in current:
                out["version"] = current["meta"]["version"]
        attach = out.get("attach")
        if isinstance(attach, dict) and isinstance(attach.get("local_file"), str):
            attach["local_file"] = self.local_file(attach["local_file"])
        return out

    def local_file(self, name: str) -> str:
        """A bare name is the desk file of that name; a path is sent as given."""
        if "/" in name:
            return name
        return str(self.local_paths.get(name, self.files / name))

    def substitute(self, value: Any, ref: str | None = None) -> Any:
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
            return str(self.error["details"]["current"]["meta"]["version"])
        if name == "next_cursor":
            assert self.next_cursor is not None, "the last find page has no next_cursor"
            return self.next_cursor
        assert self.attachment_reads, "no attachment read to take $next_line from"
        return str(int(str(self.attachment_reads[-1]["lines"]).split("-")[-1]) + 1)


def _envelope(result: Any) -> dict[str, Any]:
    body: dict[str, Any] = result.structured_content or json.loads(result.content[0].text)
    error: dict[str, Any] = body["error"]
    return error


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def git_vault(vault: Path) -> Components:
    """A vault as production keeps it: a git repository with history on (design §3a).

    `git init`, then `a2kay init` and the test kinds, then one commit of all of it, so the
    tree is clean when the server's boot recovery looks. The identity is the hermetic env's."""
    vault.mkdir(parents=True, exist_ok=True)
    _git(vault, "init", "-q", "-b", "main")
    components = init_and_build(INSTANCE, vault_root=vault)
    _git(vault, "add", "-A")
    _git(vault, "commit", "-qm", "bootstrap")
    return components


#: Read once at import: the suite's hermetic env clears every `A2KAY_*` before a test runs.
#: `1` runs every scenario on real git (`make check`, `make test-usecases-git`).
_ALL_GIT = os.environ.get("A2KAY_USECASES_GIT") == "1"


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Any:
    """Keep each phase's report on the item, so the invariant runs only after a passing body."""
    report = yield
    setattr(item, f"rep_{call.when}", report)
    return report


def _check_history(world: Agent, request: pytest.FixtureRequest) -> None:
    """The invariant after every scenario on the recording history (design §3a-revised, 2):
    nothing refused, nothing held back, not degraded, every touched path in its commit.
    `@expects_refusal` opts a scenario that writes a refused path out."""
    body = getattr(request.node, "rep_call", None)
    if body is None or not body.passed or request.node.get_closest_marker("expects_refusal") is not None:
        return
    problems = [p for history in world.histories for p in history.problems()]
    assert not problems, "history invariant: " + "; ".join(problems)


@pytest.fixture
def agent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> Iterator[Agent]:
    files, elsewhere, fakes = tmp_path / "desk", tmp_path / "elsewhere", tmp_path / "bin"
    for folder in (files, elsewhere, fakes):
        folder.mkdir()
    # `$BIN` comes first: a fake there wins over the hermetic env's refusing `launchctl`.
    monkeypatch.setenv("PATH", f"{fakes}{os.pathsep}{os.environ['PATH']}")
    with asyncio.Runner() as runner:
        under_git = _ALL_GIT or request.node.get_closest_marker("git") is not None
        world = Agent(root=tmp_path, runner=runner, files=files, elsewhere=elsewhere, monkeypatch=monkeypatch, under_git=under_git)
        if not under_git:

            def recording(vault: Path) -> RecordingHistory:
                history = RecordingHistory(vault)
                world.histories.append(history)
                return history

            # Every build in this process, a restart or an in-process command included.
            monkeypatch.setattr("a2kay.app.GitHistory", recording)
        try:
            yield world
        finally:
            try:
                world.stop()
                _check_history(world, request)
            finally:
                world.close()


def pytest_bdd_apply_tag(tag: str, function: Any) -> bool | None:
    """`@spec:<capability>` and `@bug:<bead>` are traceability, read from the feature
    files; they are not pytest markers. Every other tag is a registered marker."""
    if tag.startswith(("spec:", "bug:")):
        return True
    if tag.startswith("known_bug:"):
        # The scenario states the right behaviour and a2kay does not do it yet. It is
        # expected to fail, strictly: when the bead is fixed it passes, the run fails, and
        # the tag is removed.
        pytest.mark.xfail(reason=f"{tag}: not fixed yet", strict=True)(function)
        return True
    return None


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """A `@pending` scenario is written but its steps are not: it is reported as
    skipped. A missing step in a scenario without the tag still fails."""
    for item in items:
        if item.get_closest_marker("pending") is not None:
            item.add_marker(pytest.mark.skip(reason="pending: steps not implemented"))
