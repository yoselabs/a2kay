"""The server-side own commands: serve, models, bridge, snippet, health."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING, cast

from a2kay.core.ports import DEFAULT_PORT
from a2kay.core.typed_errors import (
    GitError,
    NotAVaultError,
    OwnerConflictError,
    SearchAssetMissingError,
    VaultFormatError,
)

if TYPE_CHECKING:
    from http.client import HTTPResponse

from a2kay.cli.commands import OWN_COMMANDS, own_args


def run_fastmcp_serve(argv: list[str]) -> None:
    """Parse the ``serve`` flags and run a2kay's FastMCP server (blocking).

    The ``serve`` option surface (``--transport`` / ``--host`` / ``--port``); the
    internal spoke binds an ephemeral loopback port itself, so there is no
    socket-path flag. A flag it does not know is refused (exit 2, naming it), and ``--help``
    prints these options and starts nothing: a swallowed flag once turned ``serve --help``
    into a running server (a2kay-1k99). ``build_components`` (inside ``serve``)
    takes the owner lock eagerly, so an already-running session surfaces as
    :class:`OwnerConflictError` — refused cleanly on stderr, never an opaque
    ``-32000``.
    """
    parser = argparse.ArgumentParser(prog="a2kay serve", description=OWN_COMMANDS["serve"])
    parser.add_argument("--transport", default="stdio", choices=["stdio", "http"], help="stdio (one client) or http (the shared server)")
    parser.add_argument("--host", default="127.0.0.1", help="http: the address to bind")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="http: the port to bind")
    # --vault pins the vault explicitly (cwd-independent); the supervisor passes it
    # so a .app / uv-run cwd never decides which vault is served.
    parser.add_argument("--vault", default=None, help="the vault to serve (default: $A2KAY_VAULT, else the current folder)")
    parser.add_argument("--log-file", default=None, help="http: also write the log here, rolled daily, 30 days kept")
    # The CLI's global options (the verbs read them too): serve honours them instead of dropping them.
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--config", default=None, help="the config home (default: $A2KAY_CONFIG_HOME or the XDG config dir)")
    args = parser.parse_args(own_args(argv, "serve"))
    from pathlib import Path  # noqa: PLC0415

    from a2kay.serve import serve  # noqa: PLC0415 — deferred: the server costs seconds to import, and only `serve` needs it

    vault_root = Path(args.vault) if args.vault else None
    config_root = Path(args.config) if args.config else None
    log_file = Path(args.log_file) if args.log_file else None
    try:
        serve(
            args.instance,
            transport=args.transport,
            host=args.host,
            port=args.port,
            vault_root=vault_root,
            config_root=config_root,
            log_file=log_file,
        )
    except (NotAVaultError, OwnerConflictError, VaultFormatError, SearchAssetMissingError, GitError) as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def run_models(argv: list[str]) -> None:
    """Pull the embedder and the reranker into the Hugging Face cache, ahead of serving (ADR 0066).

    ``a2kay models pull`` fetches what is missing at the pinned revisions into ``HF_HOME`` (the
    models volume of a container), verifies each file and says so; a file already there is not
    fetched again. The HTTP server does the same at start when a file is missing; search itself
    never downloads. Exit 1, with the reason, when a file fails to fetch or to verify.
    """
    parser = argparse.ArgumentParser(prog="a2kay models", description=OWN_COMMANDS["models"])
    actions = parser.add_subparsers(dest="action", required=True, metavar="ACTION", help="what to do with the models")
    _ = actions.add_parser(
        "pull",
        help="fetch the missing model files at their pinned revisions, then verify them",
        description="Fetch the missing model files into the Hugging Face cache at their pinned revisions, then verify them.",
    )
    _ = parser.parse_args(own_args(argv, "models"))
    import time  # noqa: PLC0415

    from a2kay.services.search.model_cache import ModelCache  # noqa: PLC0415 — only this command needs it
    from a2kay.transport.stage_log import PROGRESS_INTERVAL  # noqa: PLC0415

    last = {"at": 0.0, "done": -1}

    def progress(done: int, total: int) -> None:
        # A line at the server log's rate, and the last one: a 2 GB file must not print a line per chunk.
        if done != last["done"] and (done == total or time.monotonic() - last["at"] >= PROGRESS_INTERVAL):
            last["at"], last["done"] = time.monotonic(), done
            print(f"{done / 1_000_000:.1f} of {total / 1_000_000:.1f} MB")

    models = ModelCache.from_env()
    try:
        models.pull(progress=progress, say=print)
    except SearchAssetMissingError as exc:
        print(f"a2kay: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"models: present at their pinned revisions in {models.cache}")


def run_bridge(argv: list[str]) -> None:
    """Relay MCP between stdio and the running server, for clients that only start programs.

    Claude Desktop's Chat tab cannot reach an HTTP address; it starts ``a2kay bridge``. Starts
    the login item and waits when the server is down. Usage:
    ``a2kay bridge [--instance default] [--port 7842] [--wait 180]``.
    """
    import argparse  # noqa: PLC0415

    from a2kay.owner import bridge  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay bridge", description=OWN_COMMANDS["bridge"])
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    parser.add_argument("--wait", type=float, default=bridge.DEFAULT_WAIT, help="seconds to wait for a server that is down to come up")
    args = parser.parse_args(own_args(argv, "bridge"))
    url = f"http://{args.host}:{args.port}/mcp/"
    try:
        bridge.run(url=url, instance=args.instance, wait=args.wait)
    except bridge.ServerUnreachableError as exc:
        print(f"a2kay bridge: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def run_snippet(argv: list[str]) -> None:
    """Print the `.mcp.json` entry a client pastes to attach to the shared server.

    The canonical attach recipe (the server's url and port), so a session attaches with no
    hand-editing. Opens no store, so it is safe with a server up.
    Usage: ``a2kay snippet --port 7842``.
    """
    import argparse  # noqa: PLC0415

    from a2kay.owner.attach_recipe import mcp_json_snippet  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay snippet", description=OWN_COMMANDS["snippet"])
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    parser.add_argument("--instance", default="default", help="the instance whose derived data and lock to use")
    args = parser.parse_args(own_args(argv, "snippet"))
    print(mcp_json_snippet(instance=args.instance, host=args.host, port=args.port))


def run_health(argv: list[str]) -> None:
    """Print the shared server's ``/healthz`` and exit 0 only when it is ready (ADR 0066).

    A container's healthcheck: the JSON names the readiness stage the server waits for and
    its progress, so ``docker inspect`` shows it. Unauthenticated, as ``/healthz`` is; it
    opens no store and reads no vault.
    """
    import argparse  # noqa: PLC0415
    import urllib.error  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415

    parser = argparse.ArgumentParser(prog="a2kay health", description=OWN_COMMANDS["health"])
    parser.add_argument("--host", default="127.0.0.1", help="the server's address")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the server's port")
    parser.add_argument("--timeout", type=float, default=5.0, help="seconds to wait for an answer")
    args = parser.parse_args(own_args(argv, "health"))
    url = f"http://{args.host}:{args.port}/healthz"
    try:
        # No proxy: the server is the one this host's healthcheck means, never a proxy's.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        # `open` is typed loosely; for an http URL it is an HTTPResponse.
        with cast("HTTPResponse", opener.open(url, timeout=args.timeout)) as reply:
            body = reply.read().decode()
    except urllib.error.HTTPError as exc:
        # 503: the server answers but waits for a stage; the body says which.
        print(exc.read().decode())
        raise SystemExit(1) from exc
    except OSError as exc:
        print(f"a2kay: no server answers at {url} ({type(exc).__name__})", file=sys.stderr)
        raise SystemExit(1) from exc
    print(body)
